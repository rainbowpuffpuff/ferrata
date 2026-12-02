#!/usr/bin/env python3
"""vault/script/fork-rehearsal-v041.sh, the redeploy's post-f1-rehearsal recipe (deploy/testnet/V041-REDEPLOY.md §3.7,
the gate deploy/testnet/v040-gates.py --tag v0.4.1 reads the record of), held to this tree without a network:

- its parameter filling: the script's own jq, extracted and run, fills script/params/sepolia-v040.template.json from
  the recorded v0.4.1 zone (e2e/runs/zone-bridge-v041: lezConfig from session A, naming v0.4.1's bridge build, the
  vault its identity records, its hash the run's configId), and vault/script/deploy_core.py's own checks take the
  filled params — its programs() and vault_contract(), and its Run.check lezConfig stanza (the pairing rule: a
  v0.4.0-or-v0.4.1 bridge build needs checkpoint_b_lez040), extracted and executed as deploy_core.py runs it;
- the fixture's bindings (vault/test/real/fixtures/zone-bridge-v041.json): an 18-word journal naming this chain, the
  vault and the configuration (the hash of the filled lezConfig), word 17 the prover (twelve zero bytes, then the
  address: the run's own deployer, which proved the checkpoint itself), the seals behind RISC Zero 3.1's selector
  0xe71e6620, imageId and releaseImageId the kept post-F-1 programs, and the journal and seal the run's receipts;
- the Solidity script (vault/script/RehearsalV041F1.s.sol) reads only what the fixture gives (the v0.4.1 fixture has
  no prover field: the prover comes from the journal's word 17) and keeps every step of the v0.4.0 rehearsal's;
- the shell script's own text: what it names (the run, the fixture, the record the gate reads), the files run.json
  hashes, and the vault address the deployer's nonce predicts on Sepolia.

Nothing here runs anvil, forge or a network: the rehearsal itself does (FERRATA_FORK_URL, a public Sepolia RPC), on the
machine that has Foundry. Scratch stays in .scratch/.

    python3 -I scripts/test_fork_rehearsal_v041.py
"""
import json
import pathlib
import re
import runpy
import shlex
import shutil
import subprocess
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
VAULT = ROOT / "vault"
SCRIPT = VAULT / "script" / "fork-rehearsal-v041.sh"
SOL041 = VAULT / "script" / "RehearsalV041F1.s.sol"
SOL040 = VAULT / "script" / "RehearsalV040F1.s.sol"
TEMPLATE = VAULT / "script" / "params" / "sepolia-v040.template.json"
FIXTURE = VAULT / "test" / "real" / "fixtures" / "zone-bridge-v041.json"
RUN = ROOT / "e2e" / "runs" / "zone-bridge-v041"
GATES = ROOT / "deploy" / "testnet" / "v040-gates.py"
SCRATCH = ROOT / ".scratch"

core = runpy.run_path(str(VAULT / "script" / "deploy_core.py"))
Stop = core["Stop"]
IDENTITY = json.loads((RUN / "identity.json").read_text())
SESSION_A = json.loads((RUN / "lez" / "session-a" / "session-a.json").read_text())
RUN_PARAMS = json.loads((RUN / "params.json").read_text())
FIXTURE_JSON = json.loads(FIXTURE.read_text())


def fill():
    """The script's own parameter filling, run as the script runs it: (the filled params, the temp directory)."""
    import tempfile
    SCRATCH.mkdir(exist_ok=True)
    d = pathlib.Path(tempfile.mkdtemp(prefix="test-fork-rehearsal-v041-", dir=SCRATCH))
    text = SCRIPT.read_text()
    start = text.index('jq --arg vault "$vault_expected"')
    end = text.index('> "$logs/params.json"', start) + len('> "$logs/params.json"')
    prelude = (f'set -e\ncd {shlex.quote(str(VAULT))}\nrun={shlex.quote("../e2e/runs/zone-bridge-v041")}\n'
               f'template={shlex.quote("script/params/sepolia-v040.template.json")}\n'
               f'vault_expected="$(jq -r .vault "$run/identity.json")"\nlogs={shlex.quote(str(d))}\n')
    r = subprocess.run(["bash", "-c", prelude + text[start:end]], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads((d / "params.json").read_text()), d


def pairing_stanza():
    """Run.check's lezConfig stanza, as deploy_core.py runs it (from `c = p.get("lezConfig")` to the pairing rule)."""
    text = (VAULT / "script" / "deploy_core.py").read_text()
    start = text.index('        c = p.get("lezConfig")')
    end = text.index('        self.name = str(a.get("name", ""))', start)
    return textwrap.dedent(text[start:end])


def run_pairing(params, b=None):
    """The stanza over PARAMS (its checkpointImageIdB as `b` unless given): no Stop, or the Stop it raises."""
    b = b if b is not None else params["checkpointImageIdB"]
    ns = {"p": params, "b": b, "Stop": Stop, "config_id": core["config_id"], "CHAIN": core["CHAIN"],
          "V040_GENERATION_BRIDGES": core["V040_GENERATION_BRIDGES"], "RC_BRIDGES": core["RC_BRIDGES"],
          "IDS_31": core["IDS_31"], "str": str, "int": int, "sorted": sorted, "len": len,
          "self": type("S", (), {"expect": IDENTITY["vault"]})}
    exec(pairing_stanza(), ns)   # noqa: S102 (deploy_core.py's own checks, verbatim)


class Parameters(unittest.TestCase):
    """Step 1 of the recipe: the template filled from the recorded v0.4.1 zone, and deploy_core.py taking it."""

    @classmethod
    def setUpClass(cls):
        cls.params, cls.d = fill()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_the_script_fills_the_template_from_the_run(self):
        template = json.loads(TEMPLATE.read_text())
        self.assertEqual({k for k in self.params if k != "_source"}, {k for k in template if k != "_source"})
        self.assertIn("sepolia-v040.template.json", self.params["_source"])
        self.assertIn("zone-bridge-v041", self.params["_source"])
        for k in ("checkpointImageIdB", "checkpointImageIdA", "releaseImageId"):
            self.assertEqual(self.params[k], template[k], k)   # the template's ids, kept (ADR 0067)
        for k in ("lezConfigId", "genesisState", "nMin", "tMin", "postingTimeframe", "ethLezDefinition",
                  "tokenLezDefinition"):
            self.assertEqual(self.params[k], RUN_PARAMS[k], k)   # the zone's, from the run's params.json
        c = self.params["lezConfig"]
        self.assertEqual(sorted(c), sorted(core["CONFIG_KEYS"]))
        self.assertEqual(c, {"bedrockGenesisId": SESSION_A["bedrockGenesisId"], "channelId": SESSION_A["channel"]["id"],
                             "bridgeHeader": SESSION_A["bridge"]["header"], "bridgeImageId": SESSION_A["bridge"]["imageId"],
                             "evmChainId": SESSION_A["evmChainId"], "vault": IDENTITY["vault"],
                             "attestationRootId": SESSION_A["attestationRootId"], "salt": SESSION_A["salt"]})

    def test_deploy_cores_own_checks_take_the_filled_params(self):
        p = self.params
        b, ca, r = p["checkpointImageIdB"], p["checkpointImageIdA"], p["releaseImageId"]
        self.assertEqual(core["programs"](b, ca, r), "LEZ v0.4.0 (Logos Blockchain 0.4.0-rc.2)")
        self.assertEqual(core["vault_contract"](b), "FerrataVaultV040")
        self.assertEqual((b, ca, r), (core["IDS_31"]["checkpoint_b_lez040"], core["IDS_31"]["checkpoint_lez040"],
                                      core["IDS_31"]["release"]))
        self.assertEqual(core["config_id"](p["lezConfig"]), p["lezConfigId"])   # and the run's configId
        self.assertEqual(core["config_id"](p["lezConfig"]), IDENTITY["configId"].lower())
        bridge = p["lezConfig"]["bridgeImageId"]
        self.assertIn(bridge, core["LEZ041_BRIDGES"])       # v0.4.1's recorded build: what the gate's v0.4.1 record needs
        self.assertNotIn(bridge, core["LEZ040_BRIDGES"])    # not v0.4.0's, which the v0.4.0 rehearsal's record names
        self.assertIn(bridge, core["V040_GENERATION_BRIDGES"])
        run_pairing(p)   # Run.check's lezConfig stanza takes it: no Stop, no exception

    def test_the_pairing_rule_refuses(self):
        """deploy_core.py's own lezConfig stanza, on the filled params with one thing moved (a changed lezConfig keeps
        its hash, so the stanza reaches the check each case is about): each refusal is its own."""

        def with_config(**kw):
            c = dict(self.params["lezConfig"], **kw)
            return dict(self.params, lezConfig=c, lezConfigId=core["config_id"](c))

        v040_bridge = sorted(core["LEZ040_BRIDGES"])[0]
        rc_bridge = sorted(core["RC_BRIDGES"])[0]
        cases = (
            ("no lezConfig", {k: v for k, v in self.params.items() if k != "lezConfig"}, "no lezConfig"),
            ("another lezConfigId", dict(self.params, lezConfigId="0x" + "66" * 32), "is not the hash of lezConfig"),
            ("a configuration of another chain", with_config(evmChainId=1), "not Sepolia"),
            ("a configuration naming another vault", with_config(vault="0x" + "77" * 20), "names the vault"),
            ("a build no record names", with_config(bridgeImageId="0x" + "88" * 32),
             "no recorded build of the bridge program"),
            ("rc3's bridge build beside checkpoint_b_lez040", with_config(bridgeImageId=rc_bridge),
             "are not the same LEZ version's"),
            ("v0.4.1's bridge build beside rc3's checkpoint_b",
             dict(self.params, checkpointImageIdB=core["IDS_31"]["checkpoint_b_0_3_5"]),
             "are not the same LEZ version's"),
        )
        for label, params, said in cases:
            with self.subTest(case=label):
                with self.assertRaises(Stop) as raised:
                    run_pairing(params)
                self.assertIn(said, str(raised.exception))
        # v0.4.0's bridge build is of the same generation (ADR 0067), so deploy_core.py's own rule takes it beside
        # checkpoint_b_lez040: it is the recipe's own LEZ041_BRIDGES check (and the gate's) that refuses it, not this
        self.assertIsNone(run_pairing(with_config(bridgeImageId=v040_bridge)))
        self.assertIn(v040_bridge, core["V040_GENERATION_BRIDGES"])


class Fixture(unittest.TestCase):
    """The v0.4.1 fixture's bindings: what the recipe's step 1 checks, and what the run's record says they are."""

    @classmethod
    def setUpClass(cls):
        cls.params, cls.d = fill()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def words(self):
        j = FIXTURE_JSON["journal"][2:]
        self.assertEqual(len(j), 18 * 64, "the journal is not 18 words")
        return [j[i * 64:(i + 1) * 64] for i in range(18)]

    def test_the_journal_binds_this_chain_vault_configuration_and_prover(self):
        w = self.words()
        self.assertEqual(int(w[1], 16), int(core["CHAIN"]))     # word 1: Sepolia
        self.assertEqual(w[2][24:], IDENTITY["vault"][2:].lower())   # word 2: the vault the run's identity records
        self.assertEqual("0x" + w[3], self.params["lezConfigId"].lower())   # word 3: the filled configuration's hash
        self.assertEqual("0x" + w[6], self.params["genesisState"].lower())  # the checkpoint starts at the genesis
        self.assertEqual(int(w[4], 16), self.params["nMin"])   # FerrataVault.Checkpoint: nMin, tMin, parentState, …
        self.assertEqual(int(w[5], 16), self.params["tMin"])
        self.assertEqual(int(w[9], 16), len(FIXTURE_JSON["releases"]))   # burnCount: the two releases
        self.assertEqual(int(w[13], 16), FIXTURE_JSON["tipId"])          # the LEZ block the checkpoint was cut at
        for r in FIXTURE_JSON["releases"]:
            self.assertEqual(r["burnRoot"], "0x" + w[8])        # word 8: the burn root both releases are made under

    def test_word_17_is_the_prover_the_runs_identity_names(self):
        w = self.words()
        self.assertEqual(w[17][:24], "0" * 24, "word 17 is not twelve zero bytes and an address")
        prover = "0x" + w[17][24:]
        self.assertEqual(prover, IDENTITY.get("prover", IDENTITY["deployer"]).lower())
        self.assertEqual(prover, FIXTURE_JSON["depositor"].lower())   # the run's own deployer and depositor
        meta = self.checkpoint_meta()
        self.assertEqual(prover, meta["prover"].lower())             # the checkpoint record names it as its prover
        self.assertNotEqual(prover, "0x" + "0" * 40)

    def checkpoint_meta(self):
        """The run's checkpoint meta whose journal is the fixture's (zone-<parent>-<tip>.json, not -all/-below)."""
        for p in (RUN / "checkpoint").glob("zone-*.json"):
            if p.name.endswith(("-all.json", "-below.json")):
                continue
            m = json.loads(p.read_text())
            j = m.get("journal", "")
            j = j[2:] if j.startswith("0x") else j
            if j.lower() == FIXTURE_JSON["journal"][2:].lower():
                return m
        self.fail("no checkpoint meta in e2e/runs/zone-bridge-v041/checkpoint/ whose journal is the fixture's")

    def test_the_seals_are_risc_zero_31s(self):
        for seal in [FIXTURE_JSON["seal"]] + [r["seal"] for r in FIXTURE_JSON["releases"]]:
            self.assertEqual(seal[:10], "0xe71e6620")
            self.assertEqual(len(seal), 2 + 520, "not a 260-byte Groth16 seal")

    def test_the_programs_are_the_kept_post_f1_ones(self):
        self.assertEqual(FIXTURE_JSON["imageId"], core["IDS_31"]["checkpoint_b_lez040"])
        self.assertEqual(FIXTURE_JSON["releaseImageId"], core["IDS_31"]["release"])
        ck = [row.split("\t") for row in (ROOT / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv")
              .read_text().splitlines()[1:]]
        ids = {row[1]: row[2] for row in ck}
        self.assertEqual(FIXTURE_JSON["imageId"], ids["checkpoint_b_lez040"])
        self.assertEqual(self.params["checkpointImageIdA"], ids["checkpoint_lez040"])

    def test_the_journal_and_seal_are_the_runs_receipts(self):
        meta = self.checkpoint_meta()
        self.assertEqual(FIXTURE_JSON["journalSha256"], "0x" + meta["journal_sha256"])
        self.assertEqual((RUN / "checkpoint/receipts/journal.hex").read_text().strip(), FIXTURE_JSON["journal"])
        self.assertEqual((RUN / "checkpoint/receipts/seal.hex").read_text().strip(), FIXTURE_JSON["seal"])
        self.assertEqual(FIXTURE_JSON["keys"], SESSION_A["channel"]["keys"])
        self.assertEqual(FIXTURE_JSON["releaseCount"], len(FIXTURE_JSON["releases"]))
        self.assertEqual(len(FIXTURE_JSON["commitments"]), 2)


class Solidity(unittest.TestCase):
    """vault/script/RehearsalV041F1.s.sol: it reads only what the v0.4.1 fixture gives, and keeps the v0.4.0 steps."""

    def test_every_json_path_it_reads_is_in_the_fixture(self):
        src = SOL041.read_text()
        paths = set(re.findall(r'"(\.[A-Za-z0-9_]+)"', src))
        # ".vault" is read from FERRATA_OUT (the deployment record); the releases' fields are read per index, built
        # with string.concat; everything else from the fixture's top level
        self.assertEqual(paths, {".journal", ".seal", ".imageId", ".vault", ".token", ".denomIndex", ".recipient",
                                 ".relayer", ".relayFee", ".burnRoot", ".nullifier"}, paths)
        for at in (".token", ".denomIndex", ".recipient", ".relayer", ".relayFee", ".burnRoot", ".nullifier", ".seal"):
            self.assertIn(at, src)   # the releases' fields, read per index
            for r in FIXTURE_JSON["releases"]:
                self.assertIn(at[1:], r, at)
        for k in ("journal", "seal", "imageId", "commitments", "releases"):
            self.assertIn(k, FIXTURE_JSON)
        self.assertNotIn(".prover", src, "the v0.4.1 fixture has no prover field: the journal's word 17 is the prover")

    def test_it_keeps_every_step_of_the_v040_rehearsals(self):
        a = re.findall(r"function (\w+)\(", SOL040.read_text())
        b = re.findall(r"function (\w+)\(", SOL041.read_text())
        self.assertEqual(sorted(a), sorted(b))
        self.assertEqual(re.findall(r'SUBMIT_WITH_PROVER =\s*\n?\s*"(submitCandidate\([^"]+\))"', SOL041.read_text()),
                         [core["SUBMIT_WITH_PROVER"]])


class ShellScript(unittest.TestCase):
    """vault/script/fork-rehearsal-v041.sh's own text: what it names, and the files its run.json hashes."""

    def test_it_names_the_v041_records_and_the_gates_record(self):
        text = SCRIPT.read_text()
        for said in ("run=../e2e/runs/zone-bridge-v041", "fixture=test/real/fixtures/zone-bridge-v041.json",
                     "name=fork-v041-f1", "script/RehearsalV041F1.s.sol", "vault/results/fork-rehearsal-v041-f1/",
                     "FORK REHEARSAL 31 OK", "LEZ041_BRIDGES", "'.prover // .deployer'"):
            self.assertIn(said, text)
        self.assertNotIn("zone-bridge-v040", text)      # the v0.4.0 run's records are the v0.4.0 recipe's
        self.assertIn('POST_F1_REHEARSAL_V041 = "vault/results/fork-rehearsal-v041-f1"', GATES.read_text())
        self.assertEqual(subprocess.run(["bash", "-n", str(SCRIPT)]).returncode, 0)

    def test_run_jsons_files_exist_and_are_the_v041_ones(self):
        m = re.search(r'files = \[(.*?)\]', SCRIPT.read_text(), re.DOTALL)
        self.assertIsNotNone(m)
        files = re.findall(r'"([^"]+)"', m.group(1))
        self.assertTrue(files)
        for f in files:
            self.assertTrue((VAULT / f).is_file(), f)   # ../ paths resolve from vault/, as the script's cwd
        for said in ("script/fork-rehearsal-v041.sh", "script/RehearsalV041F1.s.sol",
                     "test/real/fixtures/zone-bridge-v041.json", "../e2e/runs/zone-bridge-v041/identity.json",
                     "../e2e/runs/zone-bridge-v041/params.json", "../e2e/runs/zone-bridge-v041/lez/session-a/session-a.json"):
            self.assertIn(said, files)
        self.assertFalse([f for f in files if "v040" in f and "sepolia-v040.template" not in f], files)

    def test_the_fork_only_addresses_differ_from_the_v040_rehearsalss(self):
        """The impersonated freeze authority, watcher and relayer are keccak of the recipe's own labels, so a rerun of
        the v0.4.0 rehearsal beside this one cannot land on the same fork-only addresses."""
        for role in ("freeze authority", "watcher", "relayer"):
            self.assertIn(f"ferrata fork rehearsal v0.4.1 F-1: {role}'", SCRIPT.read_text())


@unittest.skipUnless(shutil.which("cast"), "cast is needed (offline: it only hashes the RLP)")
class VaultAddress(unittest.TestCase):
    """What makes the rehearsal bind the proofs: the vault the zone's configuration names is the address the deployer's
    nonce gives on Sepolia (deploy_core.py checks that against the endpoint; here the prediction is computed with the
    deployer's nonce 0, the keyless label's, as the v0.4.0 rehearsal's README says of its own deployer)."""

    def test_the_recorded_vault_is_the_deployers_fourth_contract(self):
        out = subprocess.run(["cast", "compute-address", IDENTITY["deployer"], "--nonce", "3"],
                            capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.split()[-1].lower(), IDENTITY["vault"].lower())


if __name__ == "__main__":
    unittest.main()
