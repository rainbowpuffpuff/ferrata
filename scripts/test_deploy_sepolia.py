#!/usr/bin/env python3
"""vault/script/deploy_core.py (what vault/script/deploy_sepolia.py runs for the owner) end to end on a LOCAL anvil whose
chain id is Sepolia's, with throwaway keys made here: every refusal of its docstring (nothing sent, the deployer's nonce
unchanged; the configuration's hash checked against the recorded rc3 run's, which the bridge core computed), the --dry path, the signed path with its preflight, idempotence, a resume after a stop, a lost record, an
underfunded deployer stopped by the preflight, and an inherited environment that changes nothing; LEZ v0.4.0's post-F-1
programs deploy FerrataVaultV040 (read back from its code) and its pre-F-1 programs are refused. Never Sepolia, never
the Secret: the endpoint is 127.0.0.1, and scripts/pubnet.py lets no public endpoint answer for a loopback one.

    python3 -I scripts/test_deploy_sepolia.py        (anvil, cast and forge on PATH; vault/lib installed and built)

Records go to vault/deployments/fork-test-*.json (ignored by git), logs to a temporary directory.
"""

import copy
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
VAULT = ROOT / "vault"
sys.path.insert(0, str(VAULT / "script"))
import deploy_core as core  # noqa: E402

PORT, FORK_PORT = 8546, 8547
RPC = f"http://127.0.0.1:{PORT}"
ZERO = "0x" + "0" * 40
OLD_RELEASE = "0xb64900bcf741668568b3e14ef902987e305b303873ff7258c109409969eb29e9"  # release, RISC Zero 3.0.5
OLD_CHECKPOINT_B_0_3_5 = "0xafbf402314e9498f3854f02d533e2a355d4692ca2b64b913bcb0232200c63bcf"
PARAMS = json.loads((VAULT / "results" / "fork-rehearsal-31" / "params.json").read_text())
# The recorded rc3 zone's bridge configuration (its Init's fields): its hash is the run's configId, as the bridge core
# computed it (e2e/runs/zone-bridge-rc3/identity.json).
_RUN = ROOT / "e2e" / "runs" / "zone-bridge-rc3"
_S = json.loads((_RUN / "lez" / "session-a" / "session-a.json").read_text())
IDENTITY = json.loads((_RUN / "identity.json").read_text())
RC3_CONFIG = {"bedrockGenesisId": _S["bedrockGenesisId"], "channelId": _S["channel"]["id"],
              "bridgeHeader": _S["bridge"]["header"], "bridgeImageId": _S["bridge"]["imageId"],
              "evmChainId": int(_S["evmChainId"]), "vault": IDENTITY["vault"], "attestationRootId": _S["attestationRootId"],
              "salt": _S["salt"]}


# The LEZ v0.4.0 zone's bridge configuration (the zone piece's round trip, e2e/runs/zone-bridge-v040: its Init's
# fields): its bridge is LEZ v0.4.0's build (lez/results/v0.4.0/ids-v0.4.0.tsv, ferrata_bridge).
_S040 = json.loads((ROOT / "e2e" / "runs" / "zone-bridge-v040" / "lez" / "session-a" / "session-a.json").read_text())
V040_CONFIG = {"bedrockGenesisId": _S040["bedrockGenesisId"], "channelId": _S040["channel"]["id"],
               "bridgeHeader": _S040["bridge"]["header"], "bridgeImageId": _S040["bridge"]["imageId"],
               "attestationRootId": _S040["attestationRootId"], "salt": _S040["salt"]}
# A LEZ v0.4.1 zone's bridge configuration: the same fields as the v0.4.0 zone's (no v0.4.1 zone is recorded yet;
# nothing of it is deployed) with v0.4.1's bridge build, the only field check() reads of them
# (lez/results/v0.4.1/ids-v0.4.1.tsv, ferrata_bridge). A v0.4.1 zone's blocks are read by the same v0.4.0 checkpoint
# programs (ADR 0067), so its vault is FerrataVaultV040 with checkpoint_b_lez040 like a v0.4.0 zone's.
V041_CONFIG = {**V040_CONFIG, "bridgeImageId": "0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c"}


def params_for(vault: str, **config) -> dict:
    """The rehearsal's params with a configuration of the rc3 zone's fields naming `vault`, and its hash."""
    c = {**RC3_CONFIG, "vault": vault, **config}
    return {**PARAMS, "lezConfig": c, "lezConfigId": core.config_id(c)}


def sh(*a: str, check: bool = True) -> str:
    p = subprocess.run(list(a), capture_output=True, text=True, env=core.base_env())
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(a[:3])}: {p.stderr.strip()[-300:]}")
    return p.stdout.strip()


def label(text: str) -> str:
    return "0x" + sh("cast", "keccak", text)[-40:]


class Anvil:
    def __init__(self, port: int, chain: int):
        self.url = f"http://127.0.0.1:{port}"
        self.p = subprocess.Popen(["anvil", "--chain-id", str(chain), "--port", str(port), "--silent"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=core.base_env())
        for _ in range(120):
            if subprocess.run(["cast", "chain-id", "--rpc-url", self.url], capture_output=True,
                              env=core.base_env()).returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("anvil did not start")
        self.mine(32)  # the tool forks five blocks behind the head

    def mine(self, n: int = 16) -> None:
        sh("cast", "rpc", "--rpc-url", self.url, "anvil_mine", hex(n))

    def stop(self) -> None:
        self.p.kill()
        self.p.wait()


class Lez040BridgesTest(unittest.TestCase):
    """deploy_core.LEZ040_BRIDGES is the bridge program's v0.4.0 build and LEZ041_BRIDGES its v0.4.1 build, each the one
    its records name; the pairing rule takes both (no anvil)."""

    def test_the_v040_and_v041_bridges_are_the_records(self):
        def builds(tag):
            rows = [l.split("\t") for l in (ROOT / f"lez/results/{tag}/ids-{tag}.tsv").read_text().splitlines()[1:]]
            return {r[1].lower() for r in rows if r[0] == "ferrata_bridge"}
        self.assertEqual(core.LEZ040_BRIDGES, builds("v0.4.0"))
        self.assertEqual(core.LEZ041_BRIDGES, builds("v0.4.1"))
        self.assertEqual(core.V040_GENERATION_BRIDGES, builds("v0.4.0") | builds("v0.4.1"))
        self.assertIn(V040_CONFIG["bridgeImageId"].lower(), core.LEZ040_BRIDGES, "the v0.4.0 zone's Init took it")
        # v0.4.0's redeploy gate (deploy/testnet/v040-gates.py) reads LEZ040_BRIDGES alone: v0.4.1's build is not in it.
        self.assertNotIn(V041_CONFIG["bridgeImageId"].lower(), core.LEZ040_BRIDGES)
        self.assertIn(V041_CONFIG["bridgeImageId"].lower(), core.LEZ041_BRIDGES, "the v0.4.1 build is in its table")
        self.assertNotIn(RC3_CONFIG["bridgeImageId"].lower(), core.V040_GENERATION_BRIDGES)

    def test_a_v041_zones_configuration_pins_the_v040_checkpoint_programs(self):
        # check() offline (fake cast answers): a v0.4.1 zone's configuration passes only with the v0.4.0 checkpoint
        # programs, whose vault is FerrataVaultV040; rc3's programs on it, and its build on an rc3 zone, stop
        vault, deployer = "0x" + "44" * 20, "0x" + "33" * 20
        with tempfile.TemporaryDirectory(prefix="v041-bridges-") as tmp:
            run = offline_run(pathlib.Path(tmp),
                              {**params_for(vault, **V041_CONFIG),
                               "checkpointImageIdB": core.IDS_31["checkpoint_b_lez040"],
                               "checkpointImageIdA": core.IDS_31["checkpoint_lez040"]},
                              vault, deployer)
            run.check()
            self.assertIsNotNone(run.validated_params)
            self.assertEqual(run.layout, "LEZ v0.4.0 (Logos Blockchain 0.4.0-rc.2)")
            self.assertEqual(core.vault_contract(run.programs[0]), "FerrataVaultV040")
        for params, fragment in (
                (params_for(vault, **V041_CONFIG), "are not the same LEZ version's"),  # rc3's programs, v0.4.1's zone
                ({**params_for(vault), "checkpointImageIdB": core.IDS_31["checkpoint_b_lez040"],
                  "checkpointImageIdA": core.IDS_31["checkpoint_lez040"]}, "are not the same LEZ version's")):
            with self.subTest(fragment=fragment), tempfile.TemporaryDirectory(prefix="v041-bridges-") as tmp:
                run = offline_run(pathlib.Path(tmp), params, vault, deployer)
                with self.assertRaisesRegex(core.Stop, fragment):
                    run.check()
                self.assertIsNone(run.validated_params, "nothing validated, so nothing could reach Forge")


class ProgramPairsTest(unittest.TestCase):
    """deploy_core.programs alone (no anvil): of the nine rule (B) x rule (A) combinations of RISC Zero 3.1's checkpoint
    programs, the three of one block layout pass, naming it; the six crossed ones stop before anything is sent."""

    B = ("checkpoint_b", "checkpoint_b_0_3_5", "checkpoint_b_lez040")
    A = ("checkpoint", "checkpoint_0_3_5", "checkpoint_lez040")
    LAYOUTS = ("LEZ v0.4.0-rc1", "LEZ v0.4.0-rc3", "LEZ v0.4.0 (")

    def test_each_rule_b_program_takes_only_its_own_rule_a_program(self):
        ids, release = core.IDS_31, core.IDS_31["release"]
        for i, b in enumerate(self.B):
            for j, a in enumerate(self.A):
                with self.subTest(b=b, a=a):
                    if i == j:
                        self.assertIn(self.LAYOUTS[i], core.programs(ids[b], ids[a], release))
                    else:
                        with self.assertRaises(core.Stop) as ctx:
                            core.programs(ids[b], ids[a], release)
                        self.assertIn("are two block layouts' programs", str(ctx.exception))
                        self.assertIn(ids[self.A[i]], str(ctx.exception), "the message names the right rule (A) program")

    def test_unknown_programs_and_release_stop(self):
        ids, release = core.IDS_31, core.IDS_31["release"]
        with self.assertRaises(core.Stop) as ctx:
            core.programs(OLD_CHECKPOINT_B_0_3_5, ids["checkpoint_0_3_5"], release)
        self.assertIn("is not a RISC Zero 3.1 checkpoint_b", str(ctx.exception))
        with self.assertRaises(core.Stop) as ctx:
            core.programs(ids["checkpoint_b_lez040"], "0x" + "11" * 32, release)
        self.assertIn("is not a RISC Zero 3.1 checkpoint program", str(ctx.exception))
        with self.assertRaises(core.Stop) as ctx:
            core.programs(ids["checkpoint_b_lez040"], ids["checkpoint_lez040"], OLD_RELEASE)
        self.assertIn("is not the RISC Zero 3.1 release program", str(ctx.exception))
        # Upper-case hex is the caller's to lower (Run.check does); programs() compares exactly.
        with self.assertRaises(core.Stop):
            core.programs(ids["checkpoint_b_lez040"].upper(), ids["checkpoint_lez040"], release)


    def test_the_pre_f1_v040_programs_stop(self):
        # LEZ v0.4.0's checkpoint programs before internal review F-1 (17-word journals, the fee to the sender): refused
        # alone, together, and beside the post-F-1 ones; the message names the post-F-1 pair.
        ids, old, release = core.IDS_31, core.PRE_F1_LEZ040, core.IDS_31["release"]
        self.assertNotEqual(old["checkpoint_b_lez040"], ids["checkpoint_b_lez040"])
        self.assertNotEqual(old["checkpoint_lez040"], ids["checkpoint_lez040"])
        for b, a in ((old["checkpoint_b_lez040"], old["checkpoint_lez040"]),
                     (old["checkpoint_b_lez040"], ids["checkpoint_lez040"]),
                     (ids["checkpoint_b_lez040"], old["checkpoint_lez040"])):
            with self.subTest(b=b, a=a):
                with self.assertRaises(core.Stop) as ctx:
                    core.programs(b, a, release)
                self.assertIn("before internal review F-1", str(ctx.exception))
                self.assertIn(ids["checkpoint_b_lez040"], str(ctx.exception))

    def test_the_vault_is_the_one_for_the_programs_journal(self):
        ids = core.IDS_31
        self.assertEqual(core.vault_contract(ids["checkpoint_b_lez040"]), "FerrataVaultV040")
        for b in ("checkpoint_b", "checkpoint_b_0_3_5"):
            self.assertEqual(core.vault_contract(ids[b]), "FerrataVault", b)


class ValidatedProgramsTest(unittest.TestCase):
    """The program triple the tool validates is what Forge is given (no anvil): `validate_programs` keeps it and writes it
    back; `forge_params` hands it over and refuses parameters changed after it (an independent review's Medium: a later
    assignment to `self.params` was deployed unchecked while every check held)."""

    def run_for(self, b: str, a: str) -> "core.Run":
        run = core.Run({"params": {}}, "http://127.0.0.1:0", "0x" + "00" * 20, None, vault_dir=".", logs_root=".",
                       deployer="0x" + "00" * 20)
        ids = core.IDS_31
        run.params = {"checkpointImageIdB": ids[b].upper().replace("0X", "0x"), "checkpointImageIdA": ids[a],
                      "releaseImageId": ids["release"], "lezConfigId": "0x" + "ab" * 32}
        return run

    def test_the_validated_triple_is_what_forge_is_given(self):
        ids = core.IDS_31
        run = self.run_for("checkpoint_b_lez040", "checkpoint_lez040")
        triple = run.validate_programs(run.params)
        run.validated_params = copy.deepcopy(run.params)  # check() freezes here, after the rest of its validation
        self.assertEqual(triple, (ids["checkpoint_b_lez040"], ids["checkpoint_lez040"], ids["release"]))
        self.assertIn("LEZ v0.4.0", run.layout)
        forge = run.forge_params()
        self.assertEqual(tuple(forge[k] for k in run.PROGRAM_KEYS), triple)
        self.assertEqual(forge["lezConfigId"], "0x" + "ab" * 32, "the other parameters as given")

    def test_a_triple_changed_after_validation_is_refused(self):
        for key, other in (("checkpointImageIdB", "0x" + "11" * 32), ("checkpointImageIdA", core.IDS_31["checkpoint"]),
                           ("releaseImageId", "0x" + "22" * 32)):
            with self.subTest(key=key):
                run = self.run_for("checkpoint_b_lez040", "checkpoint_lez040")
                run.validate_programs(run.params)
                run.validated_params = copy.deepcopy(run.params)
                run.params[key] = other  # the review's reproduction: an assignment after the validation
                with self.assertRaises(core.Stop) as ctx:
                    run.forge_params()
                self.assertIn("not the", str(ctx.exception))
                self.assertIn("nothing is sent", str(ctx.exception))

    def test_the_parameters_file_forge_reads_is_written_from_forge_params(self):
        source = (VAULT / "script" / "deploy_core.py").read_text()
        self.assertIn(".params.json\").write_text(json.dumps(self.forge_params()))", source)
        self.assertNotIn("json.dumps(self.params)", source)

    def test_a_crossed_pair_stops_at_validation(self):
        run = self.run_for("checkpoint_b_lez040", "checkpoint_0_3_5")
        with self.assertRaises(core.Stop):
            run.validate_programs(run.params)


def offline_run(tmp: pathlib.Path, params: dict, vault: str, deployer: str) -> "core.Run":
    """A Run whose `cast` is a stand-in answering what check() asks (Sepolia's chain id, a fresh deployer with nonce 0
    whose third contract lands at `vault`): check() runs offline, and nothing is sent."""
    run = core.Run({"params": params, "freeze_authority": "0x" + "11" * 20, "watchers": "0x" + "22" * 20,
                    "expect_vault": vault, "name": "validated-params", "delta": 0}, "http://127.0.0.1:0", deployer,
                   ("{}", "pw"), vault_dir=str(tmp), logs_root=str(tmp / "logs"), deployer=deployer)

    def check_cast(*args, rpc=None):
        command = args[0]
        answers = {"chain-id": core.CHAIN, "keccak": "0x" + "ab" * 32, "balance": "1", "nonce": "0", "code": "0x"}
        if command in answers:
            return answers[command]
        if command == "compute-address":
            nonce = int(args[-1])
            return vault if nonce == 2 else "0x" + f"{nonce + 100:040x}"
        raise AssertionError(f"unexpected check cast call: {args}")

    run.cast = check_cast
    return run


class CrownScriptTest(unittest.TestCase):
    """vault/script/Crown.s.sol as e2e/crown/sepolia.sh runs it (forge script, one stage per call)."""

    def test_forge_script_runs_crowns_setUp(self):
        # forge script calls a script's setUp() only when no other function has that name: with an overload it runs
        # the stage on an empty crown.json. Pointed at a file that does not exist, setUp's read must be what fails.
        env = {**os.environ, "FERRATA_CROWN": str(VAULT / "deployments" / "crown-no-such-run.json")}
        r = subprocess.run(["forge", "script", "script/Crown.s.sol:Crown", "--sig", "waitOver()", "--offline"],
                           cwd=VAULT, env=env, capture_output=True, text=True, timeout=600)
        out = r.stdout + r.stderr
        self.assertNotEqual(r.returncode, 0, out)
        self.assertIn("vm.readFile", out, "Crown's setUp() did not run:\n" + out[-2000:])


class RcBridgesTest(unittest.TestCase):
    """deploy_core.RC_BRIDGES is docs/image-ids.md's release-candidate builds of the bridge program, and a configuration
    naming a build in neither set stops at check() (no anvil)."""

    def test_the_rc_bridges_are_the_records(self):
        rows = re.findall(r"^\| bridge program [^|]*`(ferrata_bridge\w*)` \| `(0x[0-9a-f]{64})` \|",
                          (ROOT / "docs/image-ids.md").read_text(), re.M)
        recorded = {i for name, i in rows if name != "ferrata_bridge_040"}
        self.assertEqual(len(recorded), 4, rows)
        self.assertEqual(core.RC_BRIDGES, recorded)
        self.assertIn(RC3_CONFIG["bridgeImageId"].lower(), core.RC_BRIDGES, "the recorded rc3 zone's Init took it")
        self.assertFalse(core.RC_BRIDGES & core.V040_GENERATION_BRIDGES)

    def test_an_unrecorded_bridge_build_stops_at_check(self):
        vault, deployer = "0x" + "44" * 20, "0x" + "33" * 20
        rc3 = RC3_CONFIG["bridgeImageId"].lower()
        damaged = rc3[:-1] + ("0" if rc3[-1] != "0" else "1")
        for bridge in ("0x" + "00" * 32, damaged):
            with self.subTest(bridge=bridge), tempfile.TemporaryDirectory(prefix="rc-bridges-") as tmp:
                run = offline_run(pathlib.Path(tmp), params_for(vault, bridgeImageId=bridge), vault, deployer)
                with self.assertRaisesRegex(core.Stop, "no recorded build of the bridge program"):
                    run.check()
                self.assertIsNone(run.validated_params, "nothing validated, so nothing could reach Forge")
        with tempfile.TemporaryDirectory(prefix="rc-bridges-") as tmp:  # the recorded build itself passes
            run = offline_run(pathlib.Path(tmp), params_for(vault), vault, deployer)
            run.check()
            self.assertIsNotNone(run.validated_params)


class ValidatedParameterSetTest(unittest.TestCase):
    """Everything validated by check(), not only its program triple, remains authoritative at Forge and read-back.
    All offline: check and read-back use fake cast answers, and attempt's shell is a Python stub."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="validated-params-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.deployer = "0x" + "33" * 20
        self.vault = "0x" + "44" * 20
        self.verifier = core.RISC0_VERIFIER_3_2_0
        self.stop = "0x" + "66" * 20

    def checked_run(self) -> "core.Run":
        run = offline_run(self.tmp, params_for(self.vault), self.vault, self.deployer)
        run.check()
        return run

    @staticmethod
    def mutate_after_check(run: "core.Run") -> None:
        run.params.update(lezConfigId="0x" + "12" * 32, genesisState="0x" + "34" * 32,
                          nMin=run.params["nMin"] + 8, tMin=run.params["tMin"] + 4)
        run.params["lezConfig"]["salt"] = "0x" + "56" * 32  # a nested mutation must not alter the frozen copy

    def test_a_nested_configuration_change_alone_is_refused(self):
        # only lezConfig's salt, a key one level down: a shallow copy at check() would share that dict and miss it
        run = self.checked_run()
        run.params["lezConfig"]["salt"] = "0x" + "56" * 32
        with self.assertRaisesRegex(core.Stop, "changed after validation"):
            run.forge_params()

    def test_the_roles_validated_beside_the_parameters_are_frozen_too(self):
        for change in (lambda r: setattr(r, "freeze", "0x" + "77" * 20), lambda r: r.watchers.append("0x" + "88" * 20),
                       lambda r: setattr(r, "delta", 99_999), lambda r: setattr(r, "expect", "0x" + "99" * 20),
                       lambda r: setattr(r, "verifier", "3.1.0")):
            run = self.checked_run()
            change(run)
            with self.assertRaisesRegex(core.Stop, "changed after validation"):
                run.forge_params()

    def test_verifier_3_1_0_is_never_sent(self):
        """GHSA-q269-jqj2-29mg: 3.1.0 accepts forged proofs. A rehearsal may name it; a deployment may not."""
        run = self.checked_run()
        self.assertEqual(run.verifier, "3.2.0")
        run.verifier = "3.1.0"
        with mock.patch.object(core.subprocess, "run", side_effect=AssertionError("something ran")):
            with self.assertRaisesRegex(core.Stop, "accepts forged proofs"):
                run.attempt(False, "deployment")

    def test_attempt_refuses_parameters_changed_after_check_before_running_the_shell(self):
        run = self.checked_run()
        self.mutate_after_check(run)
        shells = []

        def fake_subprocess(args, **kwargs):
            if args[:2] == ["cast", "nonce"]:
                return SimpleNamespace(returncode=0, stdout="0\n", stderr="")
            self.assertEqual(args[:2], ["bash", "script/deploy.sh"])
            env = kwargs["env"]
            deployed = json.loads((pathlib.Path(kwargs["cwd"]) / env["FERRATA_PARAMS"]).read_text())
            shells.append(deployed)
            (pathlib.Path(kwargs["cwd"]) / env["FERRATA_OUT"]).write_text(json.dumps({"uncapped": False,
                                                                                       "complete": True}))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with mock.patch.object(core.subprocess, "run", side_effect=fake_subprocess), \
                mock.patch.object(run, "read_back") as read_back:
            with self.assertRaisesRegex(core.Stop, "changed after validation"):
                run.attempt(False, "deployment")
        read_back.assert_not_called()
        self.assertEqual(shells, [], "an unvalidated parameter set never reaches the deployment shell")

    def chain_holding(self, run: "core.Run", params: dict):
        """A fake `cast call` for read_back: a deployed vault holding `params` (and the run's roles), as Forge would
        have written them."""

        def read_cast(*args, rpc=None):
            if args[0] == "sig":  # FerrataVaultV040's submission selector, which read_back looks for in the vault's code
                return "0x1234abcd"
            if args[0] == "code":  # this run's rule (B) program is a release candidate's: a FerrataVault, no such selector
                return "0x6080604052"
            self.assertEqual(args[0], "call")
            address, sig = args[1:3]
            answers = {
                "VERSION()(string)": '"3.2.0"', "SELECTOR()(bytes4)": "0x2f34b762", "owner()(address)": ZERO,
                "paused()(bool)": "false", "checkpointImageId()(bytes32)": params["checkpointImageIdB"],
                "releaseImageId()(bytes32)": params["releaseImageId"],
                "lezConfigId()(bytes32)": params["lezConfigId"],
                "genesisState()(bytes32)": params["genesisState"], "mode()(uint8)": "1",
                "admin()(address)": self.deployer, "freezeAuthority()(address)": run.freeze,
                "nMin()(uint32)": str(params["nMin"]), "tMin()(uint32)": str(params["tMin"]),
                "delta()(uint256)": str(core.RULE_B_DELTA), "deltaFloor()(uint256)": str(core.RULE_B_DELTA),
                "revokeWindow()(uint256)": "0", "maxFreeze()(uint256)": "0", "minReleaseDelay()(uint256)": "0",
                "releaseCapFloor()(uint256)": "1", "feeRecipient()(address)": ZERO,
                "globalCap(uint8)(uint256,uint256,uint256)": "0\n0\n0",
                "tokenCap(address,uint8)(uint256,uint256,uint256)": "0\n0\n0",
            }
            if sig == "verifier()(address)":
                return self.verifier if address == self.stop else self.stop
            if sig == "watchers(uint256)(address)":
                return run.watchers[0] if args[3] == "0" else ZERO
            if sig not in answers:
                raise AssertionError(f"unexpected read-back cast call: {args}")
            return answers[sig]

        return read_cast

    def record(self) -> dict:
        return {"groth16Verifier": self.verifier, "emergencyStop": self.stop, "vault": self.vault}

    def test_read_back_holds_on_a_chain_with_the_validated_values(self):
        # The control for the next test: this fake chain, holding what check() validated, is one read_back accepts
        # (before the change too), so the refusal there comes from the change, not from the stand-in.
        run = self.checked_run()
        run.cast = self.chain_holding(run, copy.deepcopy(run.params))
        run.read_back(self.record(), "http://127.0.0.1:0", "read-back test")
        self.assertIn("read-back test: 9 of 9 checks hold", run.out)

    def test_read_back_refuses_a_chain_matching_parameters_changed_after_check(self):
        run = self.checked_run()
        self.mutate_after_check(run)
        run.cast = self.chain_holding(run, run.params)  # what a Forge given the unvalidated values would have deployed
        with self.assertRaisesRegex(core.Stop, "changed after validation"):
            run.read_back(self.record(), "http://127.0.0.1:0", "read-back test")

    def test_nothing_is_handed_to_forge_before_check(self):
        run = core.Run({"params": params_for(self.vault)}, "http://127.0.0.1:0", self.deployer, None,
                       vault_dir=str(self.tmp), logs_root=str(self.tmp / "logs"), deployer=self.deployer)
        run.params = params_for(self.vault)
        with self.assertRaisesRegex(core.Stop, "not validated"):
            run.forge_params()


class DeployToolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for tool in ("anvil", "cast", "forge"):
            if not shutil.which(tool, path=core.base_env().get("PATH")):
                raise unittest.SkipTest(f"{tool} is not on PATH")
        if not (VAULT / "out" / "FerrataVault.sol" / "FerrataVault.json").exists():
            raise unittest.SkipTest("vault is not built (cd vault && forge build)")
        cls.tmp = tempfile.mkdtemp(prefix="test-deploy-")
        cls.chain = Anvil(PORT, 11155111)
        # RISC Zero's own verifier 3.2.0 where Sepolia holds it, by its deployed code (vault/test/Verifier32.t.sol's)
        v32 = json.loads((VAULT / "test/real/fixtures/risc0-verifier-3.2.0.json").read_text())
        assert v32["address"] == core.RISC0_VERIFIER_3_2_0
        sh("cast", "rpc", "--rpc-url", RPC, "anvil_setCode", v32["address"], v32["runtime"])
        cls.keys = {k: cls.new_key(k) for k in ("main", "poor", "resume", "env")}
        for k in ("main", "resume", "env"):
            sh("cast", "rpc", "--rpc-url", RPC, "anvil_setBalance", cls.keys[k][0], hex(100 * 10**18))
        # "poor" keeps a balance of 0: anvil's base fee falls with empty blocks, so only nothing at all surely fails.
        cls.chain.mine()
        cls.F, cls.W, cls.W2 = label("test: freeze authority"), label("test: watcher"), label("test: watcher 2")
        cls.keyless = label(core.KEYLESS_LABEL)
        cls.state = os.path.join(cls.tmp, "volume")  # stands for the Modal Volume the records are copied to
        cls.commits = 0

    @classmethod
    def tearDownClass(cls):
        cls.chain.stop()
        for f in (VAULT / "deployments").glob("fork-test-*"):
            f.unlink()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def new_key(cls, name: str) -> tuple[str, tuple[str, str]]:
        d = os.path.join(cls.tmp, f"key-{name}")
        os.makedirs(d)
        out = sh("cast", "wallet", "new", d, "--unsafe-password", f"pw-{name}")
        addr = re.search(r"0x[0-9a-fA-F]{40}", out).group(0)
        (path,) = [os.path.join(d, f) for f in os.listdir(d)]
        return addr, (pathlib.Path(path).read_text(), f"pw-{name}")

    def nonce(self, who: str) -> int:
        return int(sh("cast", "nonce", "--rpc-url", RPC, who))

    def predicted(self, who: str, k: int = 2) -> str:
        return sh("cast", "compute-address", who, "--nonce", str(self.nonce(who) + k)).split()[-1]

    def run_tool(self, who: str, dry: bool, name: str, **kw) -> list[str]:
        frm, key = self.keys[who]
        a = {"freeze_authority": self.F, "watchers": self.W, "expect_vault": self.predicted(frm), "name": name, "delta": 0}
        a.update(kw)
        a.setdefault("params", params_for(a["expect_vault"]))
        def commit():
            type(self).commits += 1
        return core.run(a, dry, RPC, frm, None if dry else key, vault_dir=str(VAULT), logs_root=os.path.join(self.tmp, "logs"),
                        deployer=frm, state_dir=self.state, commit=commit, fork_port=FORK_PORT)

    def refused(self, who: str, fragment: str, **kw) -> None:
        frm = self.keys[who][0]
        n0, vault = self.nonce(frm), self.predicted(frm)
        with self.assertRaises(core.Stop) as ctx:
            self.run_tool(who, False, kw.pop("name", "fork-test-refused"), **kw)
        self.assertIn(fragment, str(ctx.exception))
        self.assertEqual(self.nonce(frm), n0, "nothing sent")
        self.assertEqual(sh("cast", "code", "--rpc-url", RPC, vault), "0x")

    # ---- the configuration's hash: the bridge core's, on the recorded run ------------------------------------------
    def test_00_config_id_is_the_bridge_cores(self):
        self.assertEqual(core.config_id(RC3_CONFIG), IDENTITY["configId"])
        self.assertEqual(core.config_id(RC3_CONFIG), PARAMS["lezConfigId"])
        self.assertNotEqual(core.config_id({**RC3_CONFIG, "vault": ZERO}), IDENTITY["configId"])

    # ---- refusals (decision D1 (a), the wait, the programs, the configuration, the address) ------------------------
    def test_01_refusals(self):
        F, W, frm = self.F, self.W, self.keys["main"][0]
        vault = self.predicted(frm)
        p = lambda **o: {**params_for(vault), **o}  # noqa: E731
        no_config = {k: v for k, v in params_for(vault).items() if k != "lezConfig"}
        cases = [
            ({"watchers": ZERO}, "a watcher cannot be 0x0"),
            ({"watchers": frm}, "a watcher cannot be the deployer"),
            ({"watchers": self.keyless}, "a watcher cannot be the keyless default"),
            ({"watchers": F}, "a watcher cannot be the freeze authority"),
            ({"watchers": f"{W},{W.lower()}"}, "the same watcher twice"),
            ({"watchers": ""}, "one to three watchers"),
            ({"watchers": ",".join(label(f"w{i}") for i in range(4))}, "one to three watchers"),
            ({"freeze_authority": ZERO}, "freeze authority cannot be 0x0"),
            ({"freeze_authority": frm}, "freeze authority cannot be the deployer"),
            ({"freeze_authority": self.keyless}, "freeze authority cannot be the keyless default"),
            ({"delta": 1}, "below rule (B)'s design wait"),
            ({"delta": 3599}, "below rule (B)'s design wait"),
            ({"params": p(checkpointImageIdB=OLD_CHECKPOINT_B_0_3_5)}, "is not a RISC Zero 3.1 checkpoint_b"),
            ({"params": p(releaseImageId=OLD_RELEASE)}, "is not the RISC Zero 3.1 release program"),
            # LEZ v0.4.0's pair (checkpoint/results/lez-0-4-0/) only together: its rule (B) program beside rc3's rule (A)
            # one, and the reverse.
            ({"params": p(checkpointImageIdB=core.IDS_31["checkpoint_b_lez040"])}, "LEZ v0.4.0's programs go together"),
            ({"params": p(checkpointImageIdA=core.IDS_31["checkpoint_lez040"])}, "LEZ v0.4.0's programs go together"),
            # The release candidates' pairs crossed: rc1's rule (B) program beside rc3's rule (A) one, and the reverse.
            ({"params": p(checkpointImageIdB=core.IDS_31["checkpoint_b"])}, "are two block layouts' programs"),
            ({"params": p(checkpointImageIdA=core.IDS_31["checkpoint"])}, "are two block layouts' programs"),
            # A zone's bridge build and the checkpoint program from two LEZ versions: rc3's programs beside a v0.4.0
            # zone's configuration, and v0.4.0's beside the rc3 zone's.
            ({"params": params_for(vault, **V040_CONFIG)}, "are not the same LEZ version's"),
            ({"params": p(checkpointImageIdB=core.IDS_31["checkpoint_b_lez040"],
                          checkpointImageIdA=core.IDS_31["checkpoint_lez040"])}, "are not the same LEZ version's"),
            # A v0.4.1 zone's configuration (its bridge build) with rc3's programs, and v0.4.1's build on the rc3 zone.
            ({"params": params_for(vault, **V041_CONFIG)}, "are not the same LEZ version's"),
            ({"params": params_for(vault, bridgeImageId=V041_CONFIG["bridgeImageId"])}, "are not the same LEZ version's"),
            # LEZ v0.4.0's programs before internal review F-1, beside a v0.4.0 zone's configuration: refused.
            ({"params": {**params_for(vault, **V040_CONFIG),
                         "checkpointImageIdB": core.PRE_F1_LEZ040["checkpoint_b_lez040"],
                         "checkpointImageIdA": core.PRE_F1_LEZ040["checkpoint_lez040"]}}, "before internal review F-1"),
            ({"params": p(lezConfigId="0x" + "00" * 32)}, "lezConfigId must be the LEZ side's"),
            ({"params": p(nMin=0, tMin=0)}, "need 1 <= tMin <= nMin"),
            ({"params": p(nMin=1, tMin=2)}, "need 1 <= tMin <= nMin"),
            ({"params": no_config}, "params: no lezConfig"),
            ({"params": dict(PARAMS)}, "params: no lezConfig"),  # the rc3 zone's configId alone
            ({"params": p(lezConfigId=IDENTITY["configId"])}, "is not the hash of lezConfig"),
            ({"params": params_for(IDENTITY["vault"])}, "lezConfig names the vault"),  # another vault's configuration
            ({"params": params_for(vault, evmChainId=31337)}, "lezConfig names chain 31337"),
            ({"params": p(lezConfig={**RC3_CONFIG, "salt": "0x01"})}, "lezConfig.salt is not 32 bytes"),
            ({"expect_vault": "0x000000000000000000000000000000000000dEaD"}, "not --expect-vault"),
            ({"name": "fork-dry-x"}, "--name"),
            ({"name": "../x"}, "--name"),
        ]
        for kw, fragment in cases:
            with self.subTest(kw=list(kw), fragment=fragment):
                self.refused("main", fragment, **kw)
        # Another signer than the deployer; an endpoint of another chain.
        with self.assertRaises(core.Stop) as ctx:
            core.run({"params": dict(PARAMS)}, True, RPC, self.keys["env"][0], None, vault_dir=str(VAULT),
                     logs_root=self.tmp, deployer=frm)
        self.assertIn("not the vault deployer", str(ctx.exception))
        other = Anvil(PORT + 10, 31337)
        try:
            with self.assertRaises(core.Stop) as ctx:
                core.run({"params": dict(PARAMS)}, True, other.url, frm, None, vault_dir=str(VAULT), logs_root=self.tmp,
                         deployer=frm)
            self.assertIn("not Sepolia", str(ctx.exception))
        finally:
            other.stop()

    # ---- --dry: the whole deployment on a fork, nothing on the chain -----------------------------------------------
    def test_02_dry(self):
        frm = self.keys["main"][0]
        n0, vault = self.nonce(frm), self.predicted(frm)
        out = self.run_tool("main", True, "fork-test-main")
        self.assertTrue(any("--dry: complete" in line for line in out))
        self.assertTrue(any("--dry: 9 of 9 checks hold" in line for line in out))
        # The release candidates' programs: FerrataVault (v5), read back from its code.
        self.assertTrue(any(re.fullmatch(r"\s*vault contract\s+FerrataVault", line) for line in out), out)
        self.assertEqual(self.nonce(frm), n0)
        self.assertEqual(sh("cast", "code", "--rpc-url", RPC, vault), "0x")
        self.assertFalse((VAULT / "deployments" / "fork-test-main.json").exists())

    # ---- an underfunded deployer: the preflight stops it before anything is sent ------------------------------------
    def test_03_preflight_stops_an_underfunded_deployer(self):
        frm = self.keys["poor"][0]
        n0 = self.nonce(frm)
        with self.assertRaises(core.Stop) as ctx:
            self.run_tool("poor", False, "fork-test-poor")
        self.assertIn("preflight", str(ctx.exception))
        self.assertEqual(self.nonce(frm), n0, "the preflight's failure sent nothing")

    # ---- the signed path, end to end; then the same command again; then a lost record -------------------------------
    def test_04_signed_then_again_then_lost_record(self):
        frm = self.keys["main"][0]
        n0, vault = self.nonce(frm), self.predicted(frm)
        out = self.run_tool("main", False, "fork-test-main", watchers=f"{self.W},{self.W2}")
        text = "\n".join(out)
        self.assertIn("preflight: complete", text)
        self.assertIn("deployment: 9 of 9 checks hold", text)
        self.assertIn("script/sourcify.sh", text)  # the verification list, printed to the end
        steps = [line.split()[1] for line in out if line.strip().startswith("FERRATA_SENT")]
        self.assertEqual(len(steps), 14, "seven on the preflight's fork, seven on the chain")
        self.assertEqual(steps[-7:], ["emergencyStop", "registry", "vault", "token", "renounceStopOwner",
                                      "registerETH", "registerToken"], "the stop renounced before any registration")
        self.assertEqual(self.nonce(frm), n0 + 7)
        self.assertNotEqual(sh("cast", "code", "--rpc-url", RPC, vault), "0x")
        rec = json.loads((VAULT / "deployments" / "fork-test-main.json").read_text())
        self.assertEqual(json.loads(pathlib.Path(self.state, "fork-test-main.json").read_text()), rec, "copied to the Volume")
        self.assertGreater(self.commits, 0)
        self.assertTrue(rec["complete"])
        self.assertIs(rec["uncapped"], False)
        self.assertEqual(rec["vault"].lower(), vault.lower())
        # The same command again: it reads the record, sends nothing. (The tool forks five blocks behind the head and
        # refuses while the deployer's last transactions are newer than that: blocks pass first.)
        self.chain.mine()
        out = self.run_tool("main", False, "fork-test-main", watchers=f"{self.W},{self.W2}", expect_vault=vault)
        self.assertIn("deployment: complete in", "\n".join(out))
        self.assertEqual(self.nonce(frm), n0 + 7)
        # The container's copy lost (a new container): restored from the Volume, nothing sent.
        (VAULT / "deployments" / "fork-test-main.json").unlink()
        self.chain.mine()
        out = self.run_tool("main", False, "fork-test-main", watchers=f"{self.W},{self.W2}", expect_vault=vault)
        self.assertIn("resuming the record fork-test-main: last step done, complete True", "\n".join(out))
        self.assertEqual(self.nonce(frm), n0 + 7)
        # The record lost everywhere: refused, nothing sent (a second vault would land elsewhere).
        (VAULT / "deployments" / "fork-test-main.json").unlink()
        pathlib.Path(self.state, "fork-test-main.json").unlink()
        with self.assertRaises(core.Stop) as ctx:
            self.run_tool("main", False, "fork-test-main", expect_vault=vault)
        self.assertIn("already at --expect-vault", str(ctx.exception))
        self.assertEqual(self.nonce(frm), n0 + 7)

    # ---- a stop part way (deploy.sh run directly with a gas cap under the library's estimate), then the tool resumes --
    def test_05_resume_after_a_stop(self):
        frm, (key_json, pw) = self.keys["resume"]
        n0, vault = self.nonce(frm), self.predicted(frm)
        kd = os.path.join(self.tmp, "resume-key")
        os.makedirs(kd)
        pathlib.Path(kd, "key.json").write_text(key_json)
        pathlib.Path(kd, "pw").write_text(pw)
        (VAULT / "deployments" / "fork-test-resume.params.json").write_text(json.dumps(params_for(vault)))
        env = core.base_env()
        env.update(FERRATA_MODE="B", FERRATA_GAS_RULE="eip8037", FERRATA_PARAMS="deployments/fork-test-resume.params.json",
                   ETH_FROM=frm, FERRATA_FREEZE_AUTHORITY=self.F, FERRATA_WATCHERS=self.W, FERRATA_EXPECT_VAULT=vault,
                   FERRATA_OUT="deployments/fork-test-resume.json", FERRATA_LOG_DIR=os.path.join(self.tmp, "resume-logs"),
                   FERRATA_RPC_URL=RPC, ETH_KEYSTORE=os.path.join(kd, "key.json"), ETH_PASSWORD=os.path.join(kd, "pw"),
                   FERRATA_TX_GAS_CAP="2000000")
        p = subprocess.run(["bash", "script/deploy.sh"], cwd=VAULT, env=env, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0, "stopped by the gas cap")
        self.assertEqual(self.nonce(frm), n0 + 1, "the stop sent, then the refusal")
        self.chain.mine()
        out = self.run_tool("resume", False, "fork-test-resume", expect_vault=vault)
        text = "\n".join(out)
        self.assertIn("resuming the record fork-test-resume: last step emergencyStop", text)
        self.assertIn("deployment: 9 of 9 checks hold", text)
        self.assertEqual(self.nonce(frm), n0 + 7)
        self.assertNotEqual(sh("cast", "code", "--rpc-url", RPC, vault), "0x")

    # ---- an inherited environment changes nothing (deploy.sh's environment is an allow-list) -----------------------
    def test_06_inherited_environment_is_ignored(self):
        frm = self.keys["env"][0]
        planted = {"FERRATA_UNCAPPED": "1", "FERRATA_GROTH16_VERIFIER": label("test: planted verifier"),
                   "FERRATA_RELEASE_DELAY": "1", "FERRATA_VERIFIER": "3.1.0", "PUBNET_SEPOLIA_RPC": "https://example.invalid"}
        os.environ.update(planted)
        try:
            out = self.run_tool("env", True, "fork-test-env")
        finally:
            for k in planted:
                os.environ.pop(k, None)
        text = "\n".join(out)
        self.assertIn("--dry: 9 of 9 checks hold", text)  # capped, RISC Zero's own verifier 3.2.0
        self.assertIn(f"groth16Verifier  {core.RISC0_VERIFIER_3_2_0}", text)

    # ---- LEZ v0.4.0's programs: vault/script/params/sepolia-v040.template.json's ids deploy (--dry) and read back -----
    def test_07_lez040_programs(self):
        frm = self.keys["main"][0]
        n0, vault = self.nonce(frm), self.predicted(frm)
        t = json.loads((VAULT / "script" / "params" / "sepolia-v040.template.json").read_text())
        self.assertEqual((t["checkpointImageIdB"], t["checkpointImageIdA"], t["releaseImageId"]),
                         (core.IDS_31["checkpoint_b_lez040"], core.IDS_31["checkpoint_lez040"], core.IDS_31["release"]))
        rc3 = json.loads((VAULT / "script" / "params" / "sepolia-31.template.json").read_text())
        self.assertEqual(rc3["checkpointImageIdB"], core.IDS_31["checkpoint_b_0_3_5"], "rc3's template unchanged")
        ids = {k: t[k] for k in ("checkpointImageIdA", "checkpointImageIdB", "releaseImageId")}
        out = self.run_tool("main", True, "fork-test-v040", params={**params_for(vault, **V040_CONFIG), **ids})
        text = "\n".join(out)
        self.assertIn(f"checkpoint_b {ids['checkpointImageIdB']} (LEZ v0.4.0 (Logos Blockchain 0.4.0-rc.2))", text)
        self.assertIn("--dry: 9 of 9 checks hold", text)  # among them: the vault's checkpointImageId is v0.4.0's
        # Internal review F-1: the vault for v0.4.0's 18-word journals, read back from its code (its
        # submitCandidate(Checkpoint, address, bytes)).
        self.assertTrue(any(re.fullmatch(r"\s*vault contract\s+FerrataVaultV040", line) for line in out), out)
        self.assertEqual(self.nonce(frm), n0)

    # ---- a LEZ v0.4.1 zone's configuration: the same checkpoint programs, the same vault (needs anvil) ---------------
    def test_08_lez041_zone(self):
        # v0.4.1's bridge build names a zone of v0.4.0's generation: the v0.4.0 checkpoint programs and FerrataVaultV040
        # (ADR 0067: v0.4.1 changes no layout the parser reads), deployed --dry on a fork and read back
        frm = self.keys["main"][0]
        n0, vault = self.nonce(frm), self.predicted(frm)
        t = json.loads((VAULT / "script" / "params" / "sepolia-v040.template.json").read_text())
        ids = {k: t[k] for k in ("checkpointImageIdA", "checkpointImageIdB", "releaseImageId")}
        out = self.run_tool("main", True, "fork-test-v041", params={**params_for(vault, **V041_CONFIG), **ids})
        text = "\n".join(out)
        self.assertIn(f"checkpoint_b {ids['checkpointImageIdB']} (LEZ v0.4.0 (Logos Blockchain 0.4.0-rc.2))", text)
        self.assertIn("--dry: 9 of 9 checks hold", text)
        self.assertTrue(any(re.fullmatch(r"\s*vault contract\s+FerrataVaultV040", line) for line in out), out)
        self.assertEqual(self.nonce(frm), n0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
