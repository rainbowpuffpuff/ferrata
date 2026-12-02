#!/usr/bin/env python3
"""The test network's publisher pins on LEZ v0.4.0, and the gates script of V040-REDEPLOY.md.

    python3 -I deploy/testnet/tests/test_v040_pins.py

- deploy.sh bundle, deploy-programs.sh publish and lez/testnet04/day1.sh pin, on v0.4.0, the programs built with v0.4.0
  selected, as lez/results/v0.4.0/ids-v0.4.0.tsv records them (sha256 and image id), and rc3's on rc3, unchanged.
- ferrata-bridge-configure's params.json (V040-REDEPLOY.md §3.7's P.json) carries lezConfig, the configuration whose
  hash deploy_core.py checks against lezConfigId, decoded from crown-driver's preimage; a preimage that does not match is
  refused.
- deploy/testnet/v040-gates.py over synthetic trees: each gate passes on what it requires and fails, with its reason, on
  what it refuses; a gate whose input was not given is NOT CHECKED, and the exit status is 0 only when all pass.
Nothing runs `aws` (a stand-in records the calls), nothing leaves this machine, scratch stays in .scratch/.
"""
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / ".scratch"
GATES = TESTNET / "v040-gates.py"

RC3 = {"ferrata_lez.bin": "ddfde69bea89a5b882f55266fcb4b7c887df7debc1c9d4972d8ebea5a72eaad9",
       "ferrata_bridge_b1.bin": "537cbe7a4c6900419b54e556b9741a9e37d86adf53f5e65683aa2b22c8e9a036",
       "ferrata_holdings.bin": "504a67c071a103b5d99de10163ae97f925151b09b59c49048e50f3d315b710c5",
       "ferrata_consumer.bin": "d02e4aa394f73702fec3e9983f32e8c9743dbaa1a41d2d705fc06f1b63e94ca5"}
# Kept independently of the gate constant so mutation tests against the old implementation do not depend on new names.
RC3_BYTES_ASSERTION = (r'assert_eq!(std::fs::read(&meta).unwrap(), b"{\n  \"journal\": \"0001abff\",'
                       r'\n  \"kind\": \"release\"\n}".to_vec());')


def v040_records():
    out = {}
    for line in (ROOT / "lez/results/v0.4.0/ids-v0.4.0.tsv").read_text().splitlines()[1:]:
        c = line.split("\t")
        out[c[0]] = (c[1], c[2])
    return out


class Temporary(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test-v040-pins-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()


class Bundle(Temporary):
    """deploy.sh bundle writes the tag's SHA256SUMS into PROGRAMS_DIR and checks the files against it."""

    def bundle(self, tag, art=True):
        fake = self.d / "fake-bin"
        fake.mkdir(exist_ok=True)
        (fake / "aws").write_text("#!/bin/sh\necho \"$*\" >> \"$AWS_LOG\"\ncase \"$*\" in *describe-stacks*) echo bucket-x;; esac\n")
        (fake / "aws").chmod(0o755)
        progs = self.d / ("programs-" + tag)
        progs.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in ("FERRATA_LEZ_TAG",)}
        env.update({"PATH": f"{fake}:{env['PATH']}", "AWS_LOG": str(self.d / "aws.log"), "PROGRAMS_DIR": str(progs),
                    "TMPDIR": str(self.d), "FERRATA_LEZ_TAG": tag, "FERRATA_LEZ_TAG_FILE": str(self.d / "no-record")})
        env.pop("ART_DIR", None)
        if art:
            (self.d / "art").mkdir(exist_ok=True)
            env["ART_DIR"] = str(self.d / "art")
        r = subprocess.run(["bash", str(TESTNET / "deploy.sh"), "bundle"], env=env, capture_output=True, text=True,
                           timeout=120)
        f = progs / "SHA256SUMS"
        sums = dict(reversed(l.split("  ", 1)) for l in f.read_text().splitlines()) if f.exists() else None
        return r, sums

    def test_v040_pins_the_v040_builds(self):
        r, sums = self.bundle("v0.4.0")
        rec = v040_records()
        want = {f"{n}.bin": rec[n][1] for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer",
                                                 "ferrata_names", "ferrata_msg", "ferrata_msg_v2")}   # §3.6's three too
        self.assertEqual(sums, want)
        # the stand-in files are not the builds: refused before anything is uploaded
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("s3 cp", (self.d / "aws.log").read_text())

    def test_v040_needs_the_host_artifacts(self):
        """Review (lead, H1): on v0.4.0 the bundle carries the gated host artifacts; without ART_DIR it stops first."""
        r, sums = self.bundle("v0.4.0", art=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ART_DIR", r.stderr)
        self.assertIsNone(sums)
        self.assertFalse((self.d / "aws.log").exists())   # nothing asked of AWS (review round 4)

    def test_rc3_unchanged(self):
        r, sums = self.bundle("v0.4.0-rc3")
        self.assertEqual(sums, RC3)
        self.assertNotEqual(r.returncode, 0)


class HostArtifacts(Temporary):
    """provision.sh fetch on v0.4.0: install_host_art installs ferrata, ferrata-gasdrop, seqnet-fund and gasdrop.bin only
    when the tarball holds exactly those and SHA256SUMS as regular files, each matches its own SHA256SUMS line, each
    binary is a committed v0.4.0 build of its own name, and gasdrop.bin is gasdrop_31 (reviews: lead H1, round 4)."""

    NAMES = ("ferrata", "ferrata-gasdrop", "seqnet-fund", "gasdrop.bin")

    def run_install(self, case=None):
        text = (TESTNET / "provision.sh").read_text()
        fn = re.search(r"^install_host_art\(\) \{\n.*?^\}\n", text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(fn)
        self.assertIn('install_host_art "$BUILD/host-art.tar.gz"', text)
        art, opt, build, src = (self.d / n for n in ("art", "opt", "build", "src"))
        # the gate's clients record (HOST_RECORDS[0]): provision.sh must read the record the gate reads
        clients_record = src / "ferrata" / runpy.run_path(str(GATES))["HOST_RECORDS"][0]
        for q in (art, opt / "bin", opt / "programs", build, clients_record.parent, src / "ferrata/docs"):
            q.mkdir(parents=True, exist_ok=True)
        for n in self.NAMES:
            (art / n).write_bytes(b"\x7fELF " + n.encode())
        sums = {n: hashlib.sha256((art / n).read_bytes()).hexdigest() for n in self.NAMES}
        listed = dict(sums)
        if case == "tamper":
            listed["ferrata-gasdrop"] = "00" * 32
        lines = [f"{listed[n]}  {n}" for n in self.NAMES]
        if case == "wildcard":   # a line for gasdropXbin, none for gasdrop.bin
            lines = [l.replace("  gasdrop.bin", "  gasdropXbin") for l in lines]
        (art / "SHA256SUMS").write_text("\n".join(lines) + "\n")
        members = [*self.NAMES, "SHA256SUMS"]
        if case == "symlink":
            (art / "ferrata").unlink()
            (art / "ferrata").symlink_to(art / "ferrata-gasdrop")
        if case == "fifo":
            os.mkfifo(art / "notes")
            members.append("notes")
        if case == "extra":
            (art / "README").write_text("x")
            members.append("README")
        subprocess.run(["tar", "-czf", str(self.d / "host-art.tar.gz"), "-C", str(art), *members], check=True)
        names = {"swap": {"ferrata": "ferrata-day1"}, "unrecorded": {"seqnet-fund": None}}.get(case, {})
        clients_record.write_text("".join(
            f"{sums[n]}  ./tools-v040/{names.get(n, n)}\n" for n in self.NAMES[:3] if names.get(n, n)))
        if case == "old-record":   # the staged binaries listed only in build-3's record, which provision.sh must not read
            old_record = src / "ferrata/cli/results/v040-box-builds-3/SHA256SUMS"
            old_record.parent.mkdir(parents=True, exist_ok=True)
            old_record.write_text(clients_record.read_text())
            clients_record.write_text("".join(f"{'44' * 32}  ./tools-v040/{n}\n" for n in self.NAMES[:3]))
        guest = "11" * 32 if case == "guest" else sums["gasdrop.bin"]
        (src / "ferrata/docs/image-ids.md").write_text(
            f"| gas-drop receipt (`bridge/guests`): `gasdrop_31` | `0x{'22' * 32}` | `{guest}` | 230,648 | `{'33' * 32}` |\n")
        script = f'set -euo pipefail; OPT="{opt}"; BUILD="{build}"; SRC="{src}"; ' + fn.group(0) + f'install_host_art "{self.d}/host-art.tar.gz"'
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        installed = sorted(q.name for q in (opt / "bin").iterdir()) + sorted(q.name for q in (opt / "programs").iterdir())
        return r, installed

    def test_refusals_hold_without_errexit(self):
        text = (TESTNET / "provision.sh").read_text()
        self.assertEqual(text.count("|| { refuse "), 6)   # each refusal returns by itself, not only through set -e

    def test_reads_exactly_the_gates_records(self):
        """provision.sh fetch takes a binary from the records the host gate names and no other (an older clients record,
        whose builds the gate refuses, is not one)."""
        fn = re.search(r"^install_host_art\(\) \{\n.*?^\}\n", (TESTNET / "provision.sh").read_text(), re.M | re.S).group(0)
        lists = re.findall(r'^\s*for r in ((?:"\$SRC/ferrata/[^"]+"\s*)+); do$', fn, re.M)
        self.assertEqual(len(lists), 1, fn)
        read = tuple(re.findall(r'"\$SRC/ferrata/([^"]+)"', lists[0]))
        self.assertEqual(read, runpy.run_path(str(GATES))["HOST_RECORDS"])

    def test_installs_the_checked_artifacts(self):
        r, installed = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(installed, ["ferrata", "ferrata-gasdrop", "host-art.sha256", "seqnet-fund", "gasdrop.bin"])
        self.assertTrue(os.access(self.d / "opt/bin/seqnet-fund", os.X_OK))

    def test_each_refusal_installs_nothing(self):
        for case, said in (("tamper", "ferrata-gasdrop does not match its SHA256SUMS line"),
                           ("wildcard", "gasdrop.bin does not match its SHA256SUMS line"),
                           ("unrecorded", "seqnet-fund"),
                           ("swap", "ferrata ("),   # another name's recorded build
                           ("guest", "gasdrop.bin"),
                           ("symlink", "a directory, link or special file"),
                           ("fifo", "a directory, link or special file"),
                           ("extra", "other files than"),
                           ("old-record", "is not a committed v0.4.0 build of ferrata")):
            with self.subTest(case=case):
                shutil.rmtree(self.d / "art", ignore_errors=True)
                shutil.rmtree(self.d / "opt", ignore_errors=True)
                r, installed = self.run_install(case)
                self.assertNotEqual(r.returncode, 0, case)
                self.assertIn(said, r.stderr)
                self.assertEqual(installed, [])
                self.assertFalse((self.d / "build/host-art").exists(), case)   # what was unpacked is removed (round 5)


class Publish(Temporary):
    """deploy-programs.sh publish: programs.json names the tag's programs (v0.4.0: ferrata_bridge, its ids)."""

    def publish(self, tag):
        text = (TESTNET / "deploy-programs.sh").read_text()
        m = re.search(r"<<'EOF'\n(import json, os, sys\nkeys, state, out, tag = .*?)\nEOF\n", text, re.DOTALL)
        self.assertIsNotNone(m)
        keys, state, status = self.d / "keys", self.d / "state", self.d / "status"
        for p in (keys, state, status):
            p.mkdir()
        (keys / "accounts.json").write_text(json.dumps({"program": {"header": "P" * 44}, "bridge": {"header": "B" * 44}}))
        r = subprocess.run([sys.executable, "-I", "-c", m.group(1), str(keys), str(state), str(status / "programs.json"), tag],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((status / "programs.json").read_text())

    def test_v040(self):
        d = self.publish("v0.4.0")
        rec = v040_records()
        self.assertEqual(d["lez"], "v0.4.0")
        self.assertEqual(sorted(d["programs"]), ["ferrata_attestation", "ferrata_bridge"])
        self.assertEqual((d["programs"]["ferrata_bridge"]["image_id"], d["programs"]["ferrata_bridge"]["binary_sha256"]),
                         rec["ferrata_bridge"])
        self.assertEqual((d["programs"]["ferrata_attestation"]["image_id"],
                          d["programs"]["ferrata_attestation"]["binary_sha256"]), rec["ferrata_lez"])

    def test_rc3_unchanged(self):
        d = self.publish("v0.4.0-rc3")
        self.assertEqual(sorted(d["programs"]), ["ferrata_attestation", "ferrata_bridge_b1"])
        self.assertEqual(d["programs"]["ferrata_bridge_b1"]["image_id"],
                         "0x847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515")
        self.assertEqual(d["programs"]["ferrata_attestation"]["binary_sha256"], RC3["ferrata_lez.bin"])


class DayOneKit(unittest.TestCase):
    """lez/testnet04/day1.sh checks the tag's builds: on v0.4.0 (FERRATA_LEZ_TAG, from deploy-programs.sh) v0.4.0's."""

    def constants(self, tag):
        text = (ROOT / "lez/testnet04/day1.sh").read_text()
        m = re.search(r'^PROGRAM_SHA256=.*?^fi\n', text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        env = {k: v for k, v in os.environ.items() if k != "FERRATA_LEZ_TAG"}
        if tag:
            env["FERRATA_LEZ_TAG"] = tag
        r = subprocess.run(["bash", "-c", m.group(0) + 'echo "$PROGRAM_SHA256 $PROGRAM_IMAGE $BRIDGE_SHA256 $BRIDGE_IMAGE"'],
                           env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_v040(self):
        rec = v040_records()
        self.assertEqual(self.constants("v0.4.0"), [rec["ferrata_lez"][1], rec["ferrata_lez"][0][2:],
                                                    rec["ferrata_bridge"][1], rec["ferrata_bridge"][0][2:]])

    def test_other_tags_unchanged(self):
        for tag in (None, "v0.4.0-rc3"):
            self.assertEqual(self.constants(tag)[:2], [RC3["ferrata_lez.bin"],
                                                       "816d1fef464d25493c5bacf6e97dea288419821bc6ab052f9dd7ed29ee4f03df"])


class BridgeParams(Temporary):
    """ferrata-bridge-configure's params.json, the file V040-REDEPLOY.md §3.7 copies to P.json for deploy_sepolia.py:
    its two steps (the parameters, then the configuration's preimage decoded into lezConfig) run on a configuration as
    crown-driver writes it. The result carries every key of vault/script/params/sepolia-v040.template.json, and
    vault/script/deploy_core.py's own config_id() of its lezConfig is its lezConfigId (the check deploy_sepolia.py makes
    before anything is sent); a preimage that does not hash to the configId, or names another vault or chain, is refused
    and lezConfig is not written."""

    CONFIGURE = TESTNET / "host" / "bin" / "ferrata-bridge-configure"
    VAULT = "0x" + "5a" * 20
    BRIDGE_040 = "0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0"

    def step(self, signature):
        """The body of the configure heredoc whose `python3 -I -` line ends with SIGNATURE."""
        m = re.search(r"^python3 -I - " + re.escape(signature) + r"\n(.*?)\nEOF\n", self.CONFIGURE.read_text(),
                      re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m, signature)
        return m.group(1)

    @staticmethod
    def preimage(vault, chain=11155111, bridge=BRIDGE_040):
        words = [bytes([i]) * 32 for i in (0x11, 0x22, 0x33)]   # bedrockGenesisId, channelId, bridgeHeader
        return (b"ferrata/config/v1" + b"".join(words) + bytes.fromhex(bridge[2:]) + chain.to_bytes(32, "big")
                + bytes.fromhex(vault[2:]) + b"\x44" * 32 + b"\x55" * 32)

    def configure(self, pre, vault=None, config_vault=None, config_id=None, params_config_id=None, umask=None):
        """Both steps on a configuration whose preimage is PRE (config.json as crown-driver writes it); (exit status,
        stderr, params.json, identity.json) after them. PARAMS_CONFIG_ID: params.json's lezConfigId replaced between the
        steps (a params.json of another configuration)."""
        vault = vault or self.VAULT
        config = {"vault": config_vault or self.VAULT, "configId": config_id or "0x" + hashlib.sha256(pre).hexdigest(),
                  "preimage": "0x" + pre.hex(), "controls": {}}
        ident, cfg, params = self.d / "identity.json", self.d / "config.json", self.d / "params.json"
        ident.write_text(json.dumps({"tip": {"id": 7}, "vaultParams": {"genesisState": "0x" + "9a" * 32, "nMin": 4,
                                                                         "tMin": 3, "postingTimeframe": 0}}))
        cfg.write_text(json.dumps(config))
        ids = ("0x" + "aa" * 32, "0x" + "bb" * 32, "0x" + "cc" * 32)
        first = subprocess.run([sys.executable, "-I", "-", str(ident), str(cfg), vault, "v0.4.0", *ids],
                               input=self.step('"$B/identity.json" "$B/config.json" "$VAULT" "$TAG" "$IMG_A" "$IMG_B" "$REL_ID" <<\'EOF\' > "$B/params.json"'),
                               capture_output=True, text=True, timeout=20)
        self.assertEqual(first.returncode, 0, first.stderr)
        params.write_text(first.stdout)
        if params_config_id:
            params.write_text(json.dumps(dict(json.loads(first.stdout), lezConfigId=params_config_id)))
        second = subprocess.run([sys.executable, "-I", "-", str(ident), str(cfg), str(params), vault],
                                input=self.step('"$B/identity.json" "$B/config.json" "$B/params.json" "$VAULT" <<\'EOF\''),
                                capture_output=True, text=True, timeout=20,
                                preexec_fn=(lambda: os.umask(umask)) if umask is not None else None)
        return second.returncode, second.stderr, json.loads(params.read_text()), json.loads(ident.read_text())

    def test_params_carry_the_configuration_deploy_core_checks(self):
        core = runpy.run_path(str(ROOT / "vault/script/deploy_core.py"))
        pre = self.preimage(self.VAULT)
        rc, err, params, ident = self.configure(pre)
        self.assertEqual(rc, 0, err)
        template = json.loads((ROOT / "vault/script/params/sepolia-v040.template.json").read_text())
        self.assertEqual(set(params) - {"_source"}, set(template) - {"_source"})
        self.assertIn("sepolia-v040.template.json", params["_source"])
        c = params["lezConfig"]
        self.assertEqual(sorted(c), sorted(core["CONFIG_KEYS"]))
        self.assertEqual(core["config_id"](c), params["lezConfigId"])
        self.assertEqual(c["vault"], self.VAULT)
        self.assertEqual(c["evmChainId"], int(core["CHAIN"]))
        self.assertIn(c["bridgeImageId"], core["LEZ040_BRIDGES"])
        self.assertEqual((ident["attestationRootId"], ident["salt"]), ("0x" + "44" * 32, "0x" + "55" * 32))
        self.assertEqual((c["attestationRootId"], c["salt"]), (ident["attestationRootId"], ident["salt"]))

    def test_files_readable_and_vault_case(self):
        # R2-L1: both files the step writes are 0644 under any umask (the importer and the monitor read them as other
        # users); R2-L7: the checksummed --vault §3.7 passes (cast compute-address prints one) is taken, lezConfig's in
        # lower case
        rc, err, params, _ = self.configure(self.preimage(self.VAULT), umask=0o077)
        self.assertEqual(rc, 0, err)
        for name in ("params.json", "identity.json"):
            self.assertEqual((self.d / name).stat().st_mode & 0o777, 0o644, name)
        mixed = "0x" + self.VAULT[2:].upper()
        rc, err, params, _ = self.configure(self.preimage(self.VAULT), vault=mixed, config_vault=mixed)
        self.assertEqual(rc, 0, err)
        self.assertEqual(params["lezConfig"]["vault"], self.VAULT)

    def test_a_recorded_crown_driver_configuration(self):
        # crown-driver's own output on a recorded run (an rc zone's bridge build): the decoded words hash to its configId
        # under deploy_core's encoding, so the offsets are the bridge core's
        core = runpy.run_path(str(ROOT / "vault/script/deploy_core.py"))
        rec = json.loads((ROOT / "e2e/runs/seqnet-second-deployer-2/lez/config.json").read_text())
        pre = bytes.fromhex(rec["preimage"][2:])
        rc, err, params, _ = self.configure(pre, vault=rec["vault"], config_vault=rec["vault"], config_id=rec["configId"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(params["lezConfigId"], rec["configId"])
        self.assertEqual(core["config_id"](params["lezConfig"]), rec["configId"])

    def test_refusals_write_no_lez_config(self):
        pre = self.preimage(self.VAULT)
        cases = (
            ("a preimage byte changed", dict(pre=pre[:100] + bytes([pre[100] ^ 1]) + pre[101:],
                                             config_id="0x" + hashlib.sha256(pre).hexdigest()), "the preimage hashes to"),
            ("another vault in the preimage", dict(pre=self.preimage("0x" + "66" * 20)), "names the vault"),
            ("config.json naming another vault", dict(pre=pre, config_vault="0x" + "66" * 20), "names the vault"),
            ("mainnet's chain", dict(pre=self.preimage(self.VAULT, chain=1)), "not Sepolia"),
            ("no preimage", dict(pre=b""), "no 261-byte ferrata/config/v1 preimage"),
            ("params.json of another configuration", dict(pre=pre, params_config_id="0x" + "77" * 32), "the preimage hashes to"),
            ("config.json's configId not the preimage's hash (params.json's right)",
             dict(pre=pre, config_id="0x" + "78" * 32, params_config_id="0x" + hashlib.sha256(pre).hexdigest()), "the preimage hashes to"),
            ("another tag, the right length and hash", dict(pre=b"ferrata/config/v2" + pre[17:]), "no 261-byte ferrata/config/v1 preimage"),
        )
        for label, kw, said in cases:
            with self.subTest(case=label):
                rc, err, params, ident = self.configure(**kw)
                self.assertNotEqual(rc, 0, label)
                self.assertIn(said, err, label)
                self.assertNotIn("Traceback", err, label)
                self.assertNotIn("lezConfig", params, label)
                self.assertNotIn("salt", ident, label)


class Gates(Temporary):
    """v040-gates.py over a synthetic tree (--root) and staged artifacts."""

    def tree(self):
        t = self.d / "tree"
        # the selector gate runs lez-select.sh's own test: here a link to this tree's, which then tests this tree's
        # selector and manifests (the test finds them from its resolved path); the tree's copy of the script and
        # lockfiles is what the gate's static part reads (and the refusal cases break)
        (t / "lez/scripts").mkdir(parents=True)
        shutil.copy(ROOT / "lez/scripts/lez-select.sh", t / "lez/scripts/lez-select.sh")
        (t / "lez/scripts/test_lez_select.py").symlink_to(ROOT / "lez/scripts/test_lez_select.py")
        shutil.copytree(ROOT / "lez/lockfiles", t / "lez/lockfiles")
        (t / "scripts").mkdir(parents=True, exist_ok=True)
        shutil.copytree(ROOT / "scripts/verifylib", t / "scripts/verifylib")   # rule-b-accepted re-checks the record
        for rel in ("lez/results/v0.4.0/ids-v0.4.0.tsv",
                    "checkpoint/results/lez-0-4-0/box1/r0bf-ids.jsonl",
                    "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv",
                    "docs/image-ids.md", "deploy/testnet/deploy.sh",
                    "deploy/testnet/deploy-programs.sh", "lez/testnet04/day1.sh", "deploy/testnet/host/bin/ferrata-gasdrop-setup"):
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, t / rel)
        return t

    def gates(self, root, *args):
        r = subprocess.run([sys.executable, "-I", str(GATES), "--root", str(root), "--json", *args], capture_output=True,
                           text=True, timeout=120)
        return r.returncode, {g["gate"]: (g["status"], g["detail"]) for g in json.loads(r.stdout)}

    def test_this_tree_static_gates(self):
        rc, g = self.gates(self.tree())
        self.assertEqual(rc, 1)
        for name in ("selector", "guest-records", "publisher-pins", "gas-drop"):
            self.assertEqual(g[name][0], "PASS", (name, g[name]))
        for name in ("programs", "host-binaries", "bridge-binaries", "web"):
            self.assertEqual(g[name][0], "NOT CHECKED", (name, g[name]))
        self.assertEqual(g["rule-b-accepted"][0], "FAIL")   # the synthetic tree has no run records
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL")
        self.assertEqual(g["private-attest"][0], "FAIL")

    def test_post_f1_rehearsal(self):
        """The post-F-1 fork rehearsal gate (V040-REDEPLOY.md M1, R2-M1): it passes on this tree's record
        (vault/results/fork-rehearsal-v040-f1/), fails without a record, passes on a record holding what the gate requires, and fails on each thing missing or wrong: the params
        deploy_core.py refuses (a wrong release id, a pre-F-1 rule (A) id, a non-Sepolia or another layout's
        configuration, ...), a deployment elsewhere or of another contract, and each piece of the transcript's evidence."""
        _, g = self.gates(ROOT, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "PASS", g)   # vault/results/fork-rehearsal-v040-f1/, 30 November
        self.assertIn("vault/results/fork-rehearsal-v040-f1 (a record check, not a rerun)", g["post-f1-rehearsal"][1])
        t = self.tree()
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL")
        self.assertIn("no post-F-1 fork rehearsal recorded", g["post-f1-rehearsal"][1])
        (t / "vault/script").mkdir(parents=True)
        shutil.copy(ROOT / "vault/script/deploy_core.py", t / "vault/script/deploy_core.py")   # the gate runs its checks
        core = runpy.run_path(str(ROOT / "vault/script/deploy_core.py"))
        vault, prover = "0x5A" + "5a" * 19, "0x" + "c3" * 20
        config = {"bedrockGenesisId": "0x" + "11" * 32, "channelId": "0x" + "22" * 32, "bridgeHeader": "0x" + "33" * 32,
                  "bridgeImageId": "0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0",
                  "evmChainId": 11155111, "vault": vault.lower(), "attestationRootId": "0x" + "44" * 32,
                  "salt": "0x" + "55" * 32}
        ck = {row.split("\t")[1]: row.split("\t")[2] for row in
              (ROOT / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv").read_text().splitlines()[1:]}
        rec = t / "vault/results/fork-rehearsal-v040-f1"
        rec.mkdir(parents=True)
        good = {
            "params.json": {"checkpointImageIdB": ck["checkpoint_b_lez040"], "checkpointImageIdA": ck["checkpoint_lez040"],
                            "releaseImageId": "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd",
                            "lezConfigId": core["config_id"](config), "lezConfig": config,
                            "genesisState": "0x" + "9a" * 32, "nMin": 4, "tMin": 3},
            "deployment.json": {"chainId": 11155111, "complete": True, "vault": vault},
            "deploy.txt": "fork-dry-x: read back from the chain:\n  vault contract         FerrataVaultV040\n",
            "README.md": "the post-F-1 rehearsal\n",
            "transcript.txt": (f"13:00:00 FERRATA_OK candidate submitted: submitCandidate(c, prover, seal), prover {prover} (gas 380000)\n"
                               "13:00:01 fork clock +3601 s\n13:00:01 FERRATA_OK finalizeAttested: final, burn root accepted\n"
                               "13:00:02 FERRATA_OK release 0 paid (wei) 999000000000000\n"
                               f"13:00:03 FERRATA_OK claimOwed by {prover.upper().replace('0X', '0x')} paid (wei) 2000000000000\n"
                               "13:00:03 FERRATA_OK release 0 replayed: refused with NullifierAlreadyUsed\n13:00:04 FORK REHEARSAL 31 OK\n")}

        def write(**changes):
            files = {**good, **changes}
            for name in good:
                (rec / name).unlink(missing_ok=True)
            for name, body in files.items():
                if body is not None:
                    (rec / name).write_text(body if isinstance(body, str) else json.dumps(body))
            return self.gates(t, "--only", "post-f1-rehearsal")[1]["post-f1-rehearsal"]

        self.assertEqual(write()[0], "PASS", write())
        params = good["params.json"]

        def with_config(**kw):
            c = dict(config, **kw)
            return dict(params, lezConfig=c, lezConfigId=core["config_id"](c))

        transcript = good["transcript.txt"]
        cases = (
            # deploy_core.py's own programs() and the comparison with this tree's post-F-1 record, each said
            ("a wrong release id", {"params.json": dict(params, releaseImageId="0x" + "ab" * 32)},
             ("refuses its programs", "not the post-F-1")),
            ("a pre-F-1 rule (A) id", {"params.json": dict(params, checkpointImageIdA="0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53")},
             ("refuses its programs", "not the post-F-1")),
            ("the pre-F-1 rule (B) id", {"params.json": dict(params, checkpointImageIdB="0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f")},
             ("refuses its programs", "not the post-F-1")),
            ("rc3's programs, a layout deploy_core.py accepts for FerrataVault", {"params.json": dict(params,
                checkpointImageIdB="0x8917f58e76aa805dedc04fc5e2b70404f5078b66b271ec44aaa0c78d9f5eaf04",
                checkpointImageIdA="0x9140ec7479debc9b40529b0805095d4cfdef93a1e0500c6687a1d7ec4d7c42de")},
             ("not the post-F-1", "would not deploy FerrataVaultV040")),
            ("a non-Sepolia configuration (its hash consistent)", {"params.json": with_config(evmChainId=1)}, "not Sepolia"),
            ("rc3's B1 bridge build beside checkpoint_b_lez040", {"params.json": with_config(bridgeImageId="0x847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515")},
             "not a recorded LEZ v0.4.0 bridge build"),
            ("no lezConfig", {"params.json": {k: v for k, v in params.items() if k != "lezConfig"}}, "refuses its lezConfig"),
            ("another lezConfigId", {"params.json": dict(params, lezConfigId="0x" + "66" * 32)}, "lezConfigId is not the hash"),
            ("a zero genesis state", {"params.json": dict(params, genesisState="0x" + "00" * 32)}, "genesisState is not 32 nonzero"),
            ("tMin above nMin", {"params.json": dict(params, tMin=5)}, "not 1 <= tMin <= nMin"),
            ("the vault deployed elsewhere", {"deployment.json": dict(good["deployment.json"], vault="0x" + "66" * 20)},
             "vault at lezConfig.vault"),
            ("an incomplete deployment", {"deployment.json": dict(good["deployment.json"], complete=False)}, "vault at lezConfig.vault"),
            ("another contract read back", {"deploy.txt": "  vault contract         FerrataVault\n"}, "contract FerrataVaultV040"),
            ("the OK line followed by a STOP", {"transcript.txt": transcript + "13:00:05 STOP: release 1 refused\n"},
             "does not end with FORK REHEARSAL 31 OK"),
            ("a STOP before the OK line", {"transcript.txt": transcript.replace("13:00:04 FORK", "13:00:03 STOP: x\n13:00:04 FORK")},
             "has a STOP line"),
            ("no three-argument submission", {"transcript.txt": transcript.replace("submitCandidate(c, prover, seal)", "submitCandidate(c, seal)")},
             "submitCandidate(c, prover, seal) naming its prover"),
            ("no finalisation", {"transcript.txt": transcript.replace("finalizeAttested", "final")}, "finalizeAttested"),
            ("no release paid", {"transcript.txt": transcript.replace("release 0 paid", "release 0 queued")}, "a release paid"),
            ("claimOwed paying nothing", {"transcript.txt": transcript.replace("paid (wei) 2000000000000", "paid (wei) 0")},
             "claimOwed paid a positive amount"),
            ("claimOwed by another than the prover", {"transcript.txt": transcript.replace(f"claimOwed by {prover.upper().replace('0X', '0x')}", "claimOwed by 0x" + "d4" * 20)},
             "not the submission's prover"),
            ("no replay refused", {"transcript.txt": transcript.replace("NullifierAlreadyUsed", "a revert")}, "NullifierAlreadyUsed"),
            ("the evidence only outside FERRATA_OK lines", {"transcript.txt": "TODO: submitCandidate(c, prover, seal) prover " + prover
                                                             + " finalizeAttested release 0 paid claimOwed paid (wei) 5 NullifierAlreadyUsed\nFORK REHEARSAL 31 OK\n"},
             "submitCandidate(c, prover, seal) naming its prover"),
            ("claimOwed refused, beside a release paid on one line (the rehearsal joins a step's messages)",
             {"transcript.txt": transcript.replace(f"13:00:03 FERRATA_OK claimOwed by {prover.upper().replace('0X', '0x')} paid (wei) 2000000000000\n",
                                                   f"13:00:03 FERRATA_OK claimOwed by {prover} refused as expected (NothingOwed) "
                                                   "FERRATA_OK release 0 paid (wei) 999000000000000 (fee)\n")},
             "claimOwed paid a positive amount"),
            ("finalizeAttested and NullifierAlreadyUsed only on lines that are no FERRATA_OK message",
             {"transcript.txt": transcript.replace("13:00:01 FERRATA_OK finalizeAttested: final, burn root accepted",
                                                   "13:00:01 finalizeAttested: final, burn root accepted")
                                          .replace("13:00:03 FERRATA_OK release 0 replayed: refused with NullifierAlreadyUsed",
                                                   "13:00:03 release 0 replayed: refused with NullifierAlreadyUsed")},
             ("finalizeAttested", "NullifierAlreadyUsed")),
            ("a deployment on another chain", {"deployment.json": {"chainId": 1, "complete": True, "vault": vault}},
             "not a complete Sepolia deployment"),
            ("no deployment.json", {"deployment.json": None}, "incomplete"),
            ("no deploy.txt", {"deploy.txt": None}, "incomplete"),
            ("no README", {"README.md": None}, "incomplete"),
            ("no transcript", {"transcript.txt": None}, "incomplete"))
        for label, changes, said in cases:
            with self.subTest(case=label):
                status, detail = write(**changes)
                self.assertEqual(status, "FAIL", label)
                for s in (said,) if isinstance(said, str) else said:
                    self.assertIn(s, detail, label)
        # the round-2 review's hand-written record (.scratch/sim/sim_gate_weak.py): mainnet, the zero vault, B1's build
        zero = dict(config, evmChainId=1, vault="0x" + "00" * 20,
                    bridgeImageId="0x847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515")
        status, detail = write(**{"params.json": dict(params, lezConfig=zero, lezConfigId=core["config_id"](zero)),
                                  "transcript.txt": "TODO: FerrataVaultV040, claimOwed\nFORK REHEARSAL 31 OK\n"})
        self.assertEqual(status, "FAIL", detail)

    def test_static_gates_refuse(self):
        t = self.tree()
        (t / "lez/lockfiles/v0.4.0.patch").unlink()
        day1 = t / "lez/testnet04/day1.sh"
        day1.write_text(day1.read_text().replace("7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0", "00" * 32))
        setup = t / "deploy/testnet/host/bin/ferrata-gasdrop-setup"
        text = setup.read_text()
        setup.write_text(text.replace("""awk '$3 == "initial" && $4 == "key" {print $5}'""", """awk '$3 == "initial" && $4 == "key" {print $4}'"""))
        programs = t / "deploy/testnet/deploy-programs.sh"
        programs.write_text(programs.read_text().replace(
            'install -m 644 /opt/ferrata/programs/ferrata_bridge.bin "$FERRATA_DAY1_PROGRAMS/ferrata_bridge.bin"',
            'install -m 644 /opt/ferrata/programs/ferrata_bridge_b1.bin "$FERRATA_DAY1_PROGRAMS/ferrata_bridge.bin"'))
        deploy = t / "deploy/testnet/deploy.sh"   # the v0.4.0 branch disabled, its strings left in place (review 1b)
        dtext = deploy.read_text()
        anchor = '    if [ "$LEZ_TAG" = v0.4.0 ]; then\n      A="${ART_DIR:?'
        self.assertEqual(dtext.count(anchor), 1)
        deploy.write_text(dtext.replace(anchor, '    if false; then\n      A="${ART_DIR:?'))
        _, g = self.gates(t)
        self.assertEqual(g["selector"], ("FAIL", "no lez/lockfiles/v0.4.0.patch"))
        self.assertIn("deploy.sh bundle packs [] on v0.4.0, not v0.4.0's seven", g["publisher-pins"][1])
        self.assertIn("day1.sh does not know v0.4.0's ferrata_bridge image", g["publisher-pins"][1])
        self.assertIn("programs_dir gives the kit /opt/ferrata/programs/ferrata_bridge_b1.bin on v0.4.0", g["publisher-pins"][1])
        publish = t / "deploy/testnet/deploy-programs.sh"   # publish naming B1 on v0.4.0 (review round 2)
        publish.write_text(publish.read_text().replace('    bridge = ("ferrata_bridge", "0x7e39359d', '    bridge = ("ferrata_bridge_b1", "0x7e39359d'))
        _, g = self.gates(t)
        self.assertIn("deploy-programs.sh publish writes", g["publisher-pins"][1])
        self.assertEqual(g["gas-drop"][0], "FAIL")
        self.assertIn("the setup reads ('0x" + "ab" * 32 + "', 'key', 'refused')", g["gas-drop"][1])
        setup.write_text(text.replace("printf 'FERRATA_RELAYER_LEZ_INITIAL_KEY=%s\\n'", "printf 'X=%s\\n'"))
        _, g = self.gates(t)
        self.assertEqual(g["gas-drop"][0], "FAIL")
        self.assertIn(f"init on v0.4.0 from '/0  0x{'ab' * 32}  initial key 00{'cd' * 32}' records None, not '00{'cd' * 32}'",
                      g["gas-drop"][1])

    def test_gas_drop_runs_init_itself(self):
        """The gas-drop gate runs init (with stand-ins), not a search for its lines: the key-reading branch disabled
        with its lines left in place (a review's reproduction, `if false; then ... fi`), or the configuration written
        before the key is read, each FAIL; the tree's init PASSes."""
        t = self.tree()
        setup = t / "deploy/testnet/host/bin/ferrata-gasdrop-setup"
        text = setup.read_text()
        branch = '  if [ "$LEZ_TAG" = v0.4.0 ]; then RLK="$(relayer_v040_key)" || exit 1; fi\n'
        self.assertEqual(text.count(branch), 1)
        _, g = self.gates(t)
        self.assertEqual(g["gas-drop"][0], "PASS", g["gas-drop"])
        setup.write_text(text.replace(branch, "  if false; then\n" + branch + "  fi\n"))
        _, g = self.gates(t)
        self.assertEqual(g["gas-drop"][0], "FAIL")
        self.assertIn(f"init on v0.4.0 from '/0  0x{'ab' * 32}  initial key 00{'cd' * 32}' records None", g["gas-drop"][1])
        self.assertIn(f"init on v0.4.0 from '/0  0x{'ab' * 32}' records 'exit 0, initial key None', not 'refused'",
                      g["gas-drop"][1])
        write = "  umask 022\n"
        self.assertEqual(text.count(write), 1)
        moved = text.replace(branch, "").replace(  # the key read after the configuration is installed
            '  [ -f "$TERMS" ] || printf', branch + '  [ -f "$TERMS" ] || printf', 1)
        self.assertNotEqual(moved, text)
        setup.write_text(moved)
        _, g = self.gates(t)
        self.assertEqual(g["gas-drop"][0], "FAIL")
        self.assertIn(f"init on v0.4.0 from '/0  0x{'ab' * 32}' records 'exit 1, initial key None', not 'refused'",
                      g["gas-drop"][1])

    def test_review_round_3_refusals(self):
        """Review round 3: publish() as the script runs it, a crash-safe programs.json read, one definition per
        function, a directory is not a build, and a failing selector test says why."""
        t = self.tree()
        programs = t / "deploy/testnet/deploy-programs.sh"
        text = programs.read_text()
        call = 'python3 -I - "$FERRATA_DAY1_KEYS" "$FERRATA_DAY1_STATE" "$DATA/status/programs.json" "$LEZ_TAG" <<\'EOF\''
        self.assertEqual(text.count(call), 1)
        programs.write_text(text.replace(call, call.replace('"$LEZ_TAG"', "v0.4.0-rc3")))   # the call ignores the tag
        _, g = self.gates(t)
        self.assertIn("deploy-programs.sh publish writes", g["publisher-pins"][1])
        programs.write_text(text.replace("json.dump(d, open(out, \"w\"), indent=1)", "json.dump([d], open(out, \"w\"), indent=1)"))
        rc, g = self.gates(t)   # programs.json not an object: that gate FAILs, every gate still reports
        self.assertEqual(len(g), 11)   # every gate, post-f1-rehearsal among them
        self.assertIn("deploy-programs.sh publish writes None", g["publisher-pins"][1])
        self.assertFalse((t / ".scratch/v040-gates-publish").exists())
        programs.write_text(text)
        setup = t / "deploy/testnet/host/bin/ferrata-gasdrop-setup"
        setup.write_text(setup.read_text().replace("terms_set() {", "relayer_v040_key() { relayer_initial_key; }\nterms_set() {", 1))
        _, g = self.gates(t)
        self.assertEqual(g["gas-drop"], ("FAIL", "ferrata-gasdrop-setup defines relayer_v040_key 2 times, not once"))
        failing = t / "lez/scripts/test_lez_select.py"
        failing.unlink()
        failing.write_text("import sys\nprint('FAIL: test_v040_manifest (a stand-in)', file=sys.stderr)\nsys.exit(1)\n")
        _, g = self.gates(t)
        self.assertIn("test_lez_select.py does not pass (FAIL: test_v040_manifest (a stand-in))", g["selector"][1])
        bridge, art, p31 = self.d / "bridge-dirs", self.d / "art-dirs", self.d / "p31-empty"
        for name in ("ferrata-relayer", "monitor", "crown-driver"):
            (bridge / name).mkdir(parents=True)
        for name in ("ferrata-day1", "ferrata-updater"):
            (art / name).mkdir(parents=True)
        p31.mkdir()
        _, g = self.gates(t, "--bridge-bin", str(bridge), "--programs31", str(p31), "--art", str(art))
        for name in ("ferrata-relayer", "monitor", "crown-driver"):
            self.assertIn(f"{name} is not a regular file", g["bridge-binaries"][1])
        for name in ("ferrata-day1", "ferrata-updater"):
            self.assertIn(f"{name} is not a regular file", g["host-binaries"][1])

    def test_web_is_this_trees_site(self):
        """Review (lead, M1): the web gate passes only this tree's site, packed as README's Artifacts say; a changed, an
        extra or a missing served file fails it (an rc3 archive differs from the integrated tree in the port's files)."""
        t = self.tree()
        parts = {"build": "deploy/testnet/web/build", "explorer": "deploy/testnet/web/explorer",
                 "wallet": "deploy/testnet/web/wallet", "msg": "deploy/testnet/web/msg", "names/js": "names/js"}
        for rel in parts.values():
            shutil.copytree(ROOT / rel, t / rel, ignore=shutil.ignore_patterns("node_modules"))

        def pack(name, edit=None, drop=(), dot=False):
            stage = self.d / ("site-" + name)
            for arc, rel in parts.items():
                if arc not in drop:
                    shutil.copytree(t / rel, stage / arc, ignore=shutil.ignore_patterns("node_modules"))
            if edit:
                edit(stage)
            out = self.d / (name + ".tar.gz")
            tops = ["."] if dot else [x for x in ("build", "explorer", "wallet", "msg", "names") if (stage / x).exists()]
            subprocess.run(["tar", "-czf", str(out), "-C", str(stage), *tops], check=True)
            return out

        def changed(stage):
            f = stage / "wallet/app.js"
            f.write_text(f.read_text() + "\n// another version\n")

        def extra(stage):
            (stage / "build/extra.html").write_text("<p>not this tree's</p>")

        def missing(stage):
            (stage / "wallet/eth.js").unlink()

        _, g = self.gates(t, "--web", str(pack("good")))
        self.assertEqual(g["web"][0], "PASS", g["web"])
        # review round 5: packed as `tar -C stage .`, with umask 002's group-writable files, or without the vendor
        # build files install-web.sh does not serve (wallet/vendor/build.sh, entry.js, package*.json): still this site
        def group_writable(stage):
            os.chmod(stage / "wallet/app.js", 0o664)

        def no_vendor_build(stage):
            for f in ("build.sh", "entry.js", "package.json", "package-lock.json"):
                (stage / "wallet/vendor" / f).unlink(missing_ok=True)

        for name, edit, dot in (("dot-root", None, True), ("group-writable", group_writable, False),
                                ("no-vendor-build", no_vendor_build, False)):
            with self.subTest(case=name):
                _, g = self.gates(t, "--web", str(pack(name, edit, dot=dot)))
                self.assertEqual(g["web"][0], "PASS", g["web"])
        def fifo(stage):
            os.mkfifo(stage / "build/pipe")

        def setuid(stage):
            os.chmod(stage / "build/index.html", 0o4755)

        def writable(stage):
            os.chmod(stage / "wallet/app.js", 0o666)

        for name, edit, drop, said in (("changed", changed, (), "files that are not this tree's: wallet/app.js"),
                                       ("extra", extra, (), "build/extra.html (not in this tree)"),
                                       ("missing", missing, (), "this tree's served files missing: wallet/eth.js"),
                                       ("no-msg", None, ("msg",), "this tree's served files missing: msg/"),
                                       ("fifo", fifo, (), "build/pipe: not a regular file or directory"),
                                       ("setuid", setuid, (), "build/index.html: mode 4755"),
                                       ("writable", writable, (), "wallet/app.js: mode 666"),
                                       ("empty-dir", lambda st: (st / "build/emptydir").mkdir(), (),
                                        "directories that are not this tree's: build/emptydir")):
            with self.subTest(case=name):
                _, g = self.gates(t, "--web", str(pack(name, edit, drop)))
                self.assertEqual(g["web"][0], "FAIL", g["web"])
                self.assertIn(said, g["web"][1])
        # a member whose path has an empty part (build//<absolute path>), which the tree comparison must not follow
        good = pack("good2")
        odd = self.d / "odd.tar.gz"
        with tarfile.open(good, "r:gz") as src, tarfile.open(odd, "w:gz") as dst:
            for m in src.getmembers():
                dst.addfile(m, src.extractfile(m) if m.isfile() else None)
            body = (ROOT / "README.md").read_bytes()
            info = tarfile.TarInfo("build/" + str(ROOT / "README.md"))
            info.size = len(body)
            dst.addfile(info, io.BytesIO(body))
        _, g = self.gates(t, "--web", str(odd))
        self.assertEqual(g["web"][0], "FAIL", g["web"])
        self.assertIn("not a plain relative path", g["web"][1])

    def run_record(self, t):
        """The real v0.4.0 bridge record, copied into the tree (each case then breaks one of its files)."""
        run = t / "e2e/runs/zone-bridge-v040"
        shutil.copytree(ROOT / "e2e/runs/zone-bridge-v040", run, ignore=shutil.ignore_patterns("work"))
        return run

    def test_run_records(self):
        t = self.tree()
        run = self.run_record(t)
        _, g = self.gates(t)
        self.assertEqual(g["rule-b-accepted"][0], "PASS", g["rule-b-accepted"])

        def edit_json(rel, fn):
            def edit(r):
                d = json.loads((r / rel).read_text())
                fn(d)
                (r / rel).write_text(json.dumps(d))
            return edit

        def flip_hex(rel, at):
            def edit(r):
                h = (r / rel).read_text().strip()
                (r / rel).write_text(h[:at] + ("0" if h[at] != "0" else "1") + h[at + 1:] + "\n")
            return edit

        cases = (
            ("release-1 not mined", edit_json("manifest.json", lambda d: d["stages"]["release-1"][-1].update(status="0x0")),
             "not mined: release-1"),
            ("an rc program pinned", edit_json("params.json", lambda d: d.update(checkpointImageIdB="0x" + "8917f58e" * 8)),
             "does not pin checkpoint_b_lez040 and release_31"),
            ("no fork digest", edit_json("identity.json", lambda d: d.pop("forkDigest")), "no fork digest"),
            ("another journal", flip_hex("checkpoint/receipts/journal.hex", 70), "journal is not the native run's"),
            ("the burn root refused", edit_json("vault-checks.json", lambda d: d.update(burnRootAccepted=False)),
             "burn root not accepted"),
            ("one release", edit_json("vault-checks.json", lambda d: d["releases"].pop()), "not two paid releases"),
            # review 1c (High): a corrupted seal, a forged attestation, a changed burn: the verify module refuses them
            ("a seal byte", flip_hex("checkpoint/receipts/seal.hex", 20), "lez040-run-zone-bridge refuses the record"),
            ("an attestation signature", edit_json("zone/attestor-1/final.json",
                                                   lambda d: d.update(signature=("00" if d["signature"][:2] != "00" else "11") + d["signature"][2:])),
             "lez040-run-zone-bridge refuses the record"),
            ("a burn's amount", edit_json("checkpoint/burns.json",
                                          lambda d: d["burns"][0].update(amount="0x" + "00" * 31 + "01")),
             "lez040-run-zone-bridge refuses the record"),
        )
        for label, edit, said in cases:
            with self.subTest(case=label):
                t2 = self.d / ("tree-" + re.sub(r"\W", "-", label))
                shutil.copytree(t, t2, symlinks=True)
                edit(t2 / "e2e/runs/zone-bridge-v040")
                _, g = self.gates(t2)
                self.assertEqual(g["rule-b-accepted"][0], "FAIL", (label, g["rule-b-accepted"]))
                self.assertIn(said, g["rule-b-accepted"][1], label)
        self.assertTrue(run.is_dir())

    def test_private_attest_is_ci_s_check_stage(self):
        # the gate runs scripts/ci/sequencer-attest.sh's check stage on a copy of the record: the real record passes;
        # a bare AttestPrivately row (R4's review) and the record with AttestPrivately refused do not
        t = self.tree()
        for rel in ("scripts/ci/sequencer-attest.sh", "scripts/ci/sequencer-records.sh"):
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, t / rel)
        rec = t / "e2e/runs/ci-sequencer-attest-v040"
        shutil.copytree(ROOT / "e2e/runs/ci-sequencer-attest-v040", rec)
        _, g = self.gates(t)
        self.assertEqual(g["private-attest"][0], "PASS", g["private-attest"])
        run = rec / "records/run.tsv"
        rows = run.read_text().splitlines()
        refused = ["\t".join(c if i != 5 else "refused" for i, c in enumerate(r.split("\t")))
                   if "consumer AttestPrivately" in r else r for r in rows]
        run.write_text("\n".join(refused) + "\n")
        _, g = self.gates(t)
        self.assertEqual(g["private-attest"][0], "FAIL")
        self.assertIn("refuses the v0.4.0 attest record", g["private-attest"][1])
        run.write_text(rows[0] + "\n" + "\t".join(["fresh-private", "fresh private attestation (consumer AttestPrivately), real proof",
                                                    "ab", "692", "0", "applied"] + ["-"] * 15) + "\n")
        _, g = self.gates(t)
        self.assertEqual(g["private-attest"][0], "FAIL")

    def gates_module(self):
        """Import the gate itself for focused cases whose ELF/layout tools are local stand-ins."""
        spec = importlib.util.spec_from_file_location("v040_gates_under_test", GATES)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(module)
        return module

    def release_journal_source_fixture(self):
        """Synthetic weakened-descendant and fixed-non-descendant commits, only in a throwaway bare clone."""
        m = self.gates_module()
        work = self.d / "release-source"
        work.mkdir()
        repo = work / "clone.git"
        env = os.environ.copy()
        env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "v040 gate test", "GIT_AUTHOR_EMAIL": "v040-gate@example.invalid",
                    "GIT_COMMITTER_NAME": "v040 gate test", "GIT_COMMITTER_EMAIL": "v040-gate@example.invalid"})
        subprocess.run(["git", "clone", "--quiet", "--shared", "--bare", str(ROOT), str(repo)],
                       env=env, capture_output=True, text=True, timeout=60, check=True)

        def git(*args, input_text=None, check=True):
            return subprocess.run(["git", "-C", str(repo), *args], env=env, input=input_text, capture_output=True,
                                  text=True, timeout=30, check=check)

        def commit_with_flow(parent, source, message):
            blob = git("hash-object", "-w", "--stdin", input_text=source).stdout.strip()
            git("read-tree", parent)
            git("update-index", "--add", "--cacheinfo", "100644", blob, "cli/src/flow.rs")
            tree = git("write-tree").stdout.strip()
            return git("commit-tree", tree, "-p", parent, "-m", message).stdout.strip()

        head = git("rev-parse", "HEAD").stdout.strip()
        fixed_source = git("show", "HEAD:cli/src/flow.rs").stdout
        self.assertEqual(fixed_source.count(RC3_BYTES_ASSERTION), 1)
        weakened_source = fixed_source.replace(RC3_BYTES_ASSERTION,
                                               'assert_eq!(std::fs::read(&meta).unwrap(), b"{}".to_vec());')
        descendant = commit_with_flow(head, weakened_source, "test: weaken the rc3-bytes assertion")
        # Putting the fixed file on the old build record's parent is an independent implementation, not a descendant
        # of f06af1af. No checkout, branch or reset of the real repository is involved.
        old_parent = m.rewritten("9917e26c86e5600d5353e3a598217f6a9e376003")  # its id since the history rewrite
        non_descendant = commit_with_flow(old_parent, fixed_source, "test: independently add the rc3-bytes assertion")
        self.assertEqual(git("merge-base", "--is-ancestor", m.rewritten(m.RELEASE_JOURNAL_TEST_SINCE), descendant,
                             check=False).returncode, 0)
        self.assertEqual(git("merge-base", "--is-ancestor", m.rewritten(m.RELEASE_JOURNAL_TEST_SINCE), non_descendant,
                             check=False).returncode, 1)

        t = self.d / "release-source-tree"
        copied = t / m.FERRATA_BUILD_RECORD
        copied.parent.parent.mkdir(parents=True)
        shutil.copytree(ROOT / os.path.dirname(m.FERRATA_BUILD_RECORD), copied.parent)
        line = next(l for l in copied.read_text().splitlines() if l.endswith("/ferrata"))
        return m, repo, t, line.split()[0], descendant, non_descendant

    def test_release_journal_source_refuses_weakened_descendant(self):
        """PRIOR Medium 1: ancestry cannot make a descendant's weakened rc3-bytes assertion pass."""
        m, repo, t, ferrata_sha, descendant, _ = self.release_journal_source_fixture()
        (t / m.FERRATA_BUILD_INFO).write_text(f"commit {descendant}\n")
        with mock.patch.object(m, "GATES_REPO", str(repo)):
            problem = m.release_journal_problem(str(t), ferrata_sha)
        self.assertIsNotNone(problem, "the ancestry-only gate accepted the weakened descendant")
        self.assertIn(f"cli/src/flow.rs at {descendant[:8]} does not have", problem or "")
        self.assertIn("exact rc3-bytes assertion", problem or "")
        self.assertIn("is an ancestor of", problem or "")   # provenance is still reported, not used to accept

    def test_release_journal_source_accepts_fixed_non_descendant(self):
        """PRIOR Medium 1: an independent branch with the exact assertion passes without f06af1af ancestry."""
        m, repo, t, ferrata_sha, _, non_descendant = self.release_journal_source_fixture()
        (t / m.FERRATA_BUILD_INFO).write_text(f"commit {non_descendant}\n")
        with mock.patch.object(m, "GATES_REPO", str(repo)):
            problem = m.release_journal_problem(str(t), ferrata_sha)
        self.assertIsNone(problem, "the exact fixed assertion on a non-descendant must be accepted")
        notes = []
        with mock.patch.object(m, "GATES_REPO", str(repo)):
            self.assertIsNone(m.release_journal_problem(str(t), ferrata_sha, notes))
        self.assertEqual(len(notes), 1)
        self.assertIn("is not an ancestor of", notes[0])
        self.assertIn("exact source assertion is decisive", notes[0])

    def test_current_checkpoint_records_are_post_f1(self):
        records = self.gates_module().checkpoint_records(ROOT)
        self.assertEqual(records["checkpoint_b_lez040"],
                         ("0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b",
                          "2f388bdef700b28b361e91285c78b6e05604d4ef30567eab36d7e21da9be777c"))
        self.assertEqual(records["checkpoint_lez040"],
                         ("0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f",
                          "0fbc547ff9e6c9566670ed4d28ba15d496b44310c58a2a015d896ca0de80d23c"))
        self.assertEqual(records["segment_lez040"][0],
                         "0xaced869adae255d5595f0f6c4ae20fdb30d2aa9a69a9ca3250bba0df3aa9557d")

    def test_a_superseded_checkpoint_record_pins_nothing(self):
        # Review round 1: the record is named by path; once superseded, its ids must not keep passing the gates.
        m = self.gates_module()
        t = self.tree()
        self.assertIn("checkpoint_b_lez040", m.checkpoint_records(str(t)))
        (t / m.CHECKPOINT_SUPERSEDED).write_text("{}\n")
        self.assertEqual(m.checkpoint_records(str(t)), {})
        status, detail = m.gate_guest_records(str(t), SimpleNamespace())
        self.assertEqual(status, "FAIL", detail)
        self.assertIn("record is superseded", detail)

    def test_staged_checkpoint_binaries_are_post_f1_and_name_bound(self):
        """Post-F-1 staged bytes pass; either pre-F-1 guest, or a post-F-1 guest under the other's name, fails.

        The repository retains hashes, not these binaries. Stand-in paths therefore represent files with the actual
        committed hashes below; sha256 is the test seam, while the gate reads the records without alteration.
        """
        m = self.gates_module()
        t = self.tree()
        post = {name: b"\x7fELF post-F-1 " + name.encode() for name in ("checkpoint_b_lez040", "checkpoint_lez040")}
        pre = {name: b"\x7fELF pre-F-1 " + name.encode() for name in post}
        fingerprints = {
            post["checkpoint_b_lez040"]: "2f388bdef700b28b361e91285c78b6e05604d4ef30567eab36d7e21da9be777c",
            post["checkpoint_lez040"]: "0fbc547ff9e6c9566670ed4d28ba15d496b44310c58a2a015d896ca0de80d23c",
            pre["checkpoint_b_lez040"]: "c6ce9c21ff3175dc5a90e17c207c58fa1de5599c6d65eee10b80da386e8dea9c",
            pre["checkpoint_lez040"]: "84f9f45da8e43a1edb3b373141c1123f4463604a63039238f98726b281da99ba",
        }

        bridge, p31 = self.d / "post-f1-bridge", self.d / "post-f1-p31"
        bridge.mkdir()
        p31.mkdir()
        for name in m.BRIDGE_BINARIES:
            body = b"\x7fELF host tool " + name.encode()
            (bridge / name).write_bytes(body)
            (bridge / name).chmod(0o755)
        args = SimpleNamespace(bridge_bin=str(bridge), programs31=str(p31))
        real_sha256 = m.sha256
        release_sha = "d0fdcac9fa71ee87d22014ccfbb90f4ac543ae2559838d85a9dd0315c7cae2ac"

        def staged_sha256(path):
            if os.path.basename(path) == "release.bin":
                return release_sha
            body = pathlib.Path(path).read_bytes() if os.path.isfile(path) else b""
            return fingerprints.get(body, real_sha256(path))

        def check(bodies):
            for name, body in bodies.items():
                (p31 / (name + ".bin")).write_bytes(body)
            (p31 / "release.bin").write_bytes(b"release stand-in")
            return m.gate_bridge_binaries(str(t), args)

        with mock.patch.object(m, "run", return_value=(0, "v0.4.0")), \
                mock.patch.object(m, "chain_build_problem", return_value=""), \
                mock.patch.object(m, "sha256", side_effect=staged_sha256):
            self.assertEqual(check(post)[0], "PASS")
            for label, name, bodies in (
                    ("pre-F-1 rule B", "checkpoint_b_lez040", {**post, "checkpoint_b_lez040": pre["checkpoint_b_lez040"]}),
                    ("pre-F-1 rule A", "checkpoint_lez040", {**post, "checkpoint_lez040": pre["checkpoint_lez040"]}),
                    ("post-F-1 rule A under rule B's name", "checkpoint_b_lez040",
                     {**post, "checkpoint_b_lez040": post["checkpoint_lez040"]})):
                with self.subTest(case=label):
                    status, detail = check(bodies)
                    self.assertEqual(status, "FAIL")
                    self.assertIn(f"{name}.bin is not the recorded build", detail)

    def test_staged_artifacts(self):
        t = self.tree()
        rec = v040_records()
        progs = self.d / "programs"
        progs.mkdir()
        for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer"):
            (progs / f"{n}.bin").write_bytes(b"not the build " + n.encode())
        (progs / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((progs / f).read_bytes()).hexdigest()}  {f}\n"
                                                  for f in sorted(os.listdir(progs)) if f.endswith(".bin")))
        bridge, p31, art = self.d / "bridge", self.d / "p31", self.d / "art"
        for p in (bridge, p31, art):
            p.mkdir()
        for name, flag, out in (("ferrata_attestor", "layout", "v0.4.0"), ("realblocks-crown", "--layout", "v0.4.0-rc1")):
            (bridge / name).write_text(f"#!/bin/sh\n[ \"$1\" = {flag} ] && echo {out}\n")
            (bridge / name).chmod(0o755)
        for name in ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata-relayer", "ferrata-gasdrop"):
            (art / name).write_text("#!/bin/sh\nexit 0\n")
            (art / name).chmod(0o755)
        (art / "ferrata").write_text("#!/bin/sh\necho '{\"result\": {\"public\": [{\"initialKey\": \"00" + "ab" * 32 + "\"}]}}'\n")
        (art / "ferrata").chmod(0o755)
        site = self.d / "site"
        for rel in ("build/index.html", "explorer/index.html", "explorer/config.json", "wallet/index.html", "wallet/config.json"):
            (site / rel).parent.mkdir(parents=True, exist_ok=True)
            (site / rel).write_text("{}" if rel.endswith(".json") else "<p>x</p>")
        web = self.d / "web.tar.gz"
        subprocess.run(["tar", "-czf", str(web), "-C", str(site), "build", "explorer", "wallet"], check=True)
        bad_web = self.d / "bad-web.tar.gz"   # one unrelated file is not a site
        subprocess.run(["tar", "-czf", str(bad_web), "-C", str(art), "ferrata"], check=True)
        dirs = self.d / "dirs-site"   # directories named as the site's files (review 1b)
        for rel in ("build/index.html", "explorer/index.html", "explorer/config.json", "wallet/index.html"):
            (dirs / rel).mkdir(parents=True)
        (dirs / "wallet/config.json").write_text("{}")
        dirs_web = self.d / "dirs-web.tar.gz"
        subprocess.run(["tar", "-czf", str(dirs_web), "-C", str(dirs), "build", "explorer", "wallet"], check=True)
        empty = self.d / "empty-site"   # the site's files, all empty (review 1c)
        for rel in ("build/index.html", "explorer/index.html", "explorer/config.json", "wallet/index.html", "wallet/config.json"):
            (empty / rel).parent.mkdir(parents=True, exist_ok=True)
            (empty / rel).write_text("")
        empty_web = self.d / "empty-web.tar.gz"
        subprocess.run(["tar", "-czf", str(empty_web), "-C", str(empty), "build", "explorer", "wallet"], check=True)
        rc, g = self.gates(t, "--programs", str(progs), "--art", str(art), "--bridge-bin", str(bridge),
                           "--programs31", str(p31), "--web", str(web))
        self.assertEqual(rc, 1)
        self.assertIn("ferrata_lez.bin: sha256 is not the v0.4.0 record's", g["programs"][1])
        for name in ("ferrata_names", "ferrata_msg", "ferrata_msg_v2"):   # §3.6's three are required too (review, lead M2)
            self.assertIn(f"no {name}.bin", g["programs"][1])
        self.assertIn("no executable seqnet-fund", g["host-binaries"][1])
        self.assertIn("ferrata-day1 is not an ELF executable", g["host-binaries"][1])   # empty scripts are not builds
        self.assertIn("realblocks-crown reads LEZ layout 'v0.4.0-rc1'", g["bridge-binaries"][1])
        self.assertIn("no e2e/runs/zone-bridge-v040/zone/node-answers.tar.zst to check realblocks-crown against",
                      g["bridge-binaries"][1])   # the chain build is checked by behaviour on the round trip's record
        self.assertIn("no executable monitor", g["bridge-binaries"][1])   # install-bridge.sh's five binaries
        self.assertIn("ferrata_attestor is not an ELF executable", g["bridge-binaries"][1])   # a stand-in printing v0.4.0
        self.assertIn("no gasdrop.bin", g["host-binaries"][1])
        self.assertIn("no checkpoint_b_lez040.bin", g["bridge-binaries"][1])
        self.assertEqual(g["web"][0], "FAIL", g["web"])   # a well-formed archive that is not this tree's site (lead M1)
        self.assertIn("files that are not this tree's", g["web"][1])
        # the chain build by behaviour on the round trip's record (review, lead M3: the string alone passed before)
        self.run_record(t)
        crown = bridge / "realblocks-crown"
        layout = '[ "$1" = --layout ] && { echo v0.4.0; exit 0; }\n'
        out_arg = ('o=""; p=""; v=""; while [ $# -gt 0 ]; do case "$1" in --out) o="$2";; --parent-state) p="$2";;'
                   ' --prover) v="$2";; esac; shift; done\n')
        rec_input = f"{t}/e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.input"
        pre_f1 = f'mkdir -p "$o" && cp "{rec_input}" "$o/"\n'
        # the post-F-1 v0.4.0 build: the proven input, then the 20 bytes of --prover (internal review F-1)
        proven = (f'mkdir -p "$o" && cp "{rec_input}" "$o/" && python3 -I -c'
                  ' "import sys; sys.stdout.buffer.write(bytes.fromhex(sys.argv[1][2:]))" "$v" >> "$o/zone-25-114.input"\n')
        new_state = json.loads((ROOT / "e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.json").read_text())["new_state"]
        state = f"""printf '%s\\n' '{{"tip_id": 114, "digest": "{new_state}"}}' > "$o/state.json"\n"""
        refuse = '[ -n "$p" ] && { echo "--parent-state $p: not a state" >&2; exit 1; }\n'
        for name, body, said in (
                ("the string only", "# --parent-state\nexit 0\n", "does not re-derive the round trip's proven input"),
                ("a pre-F-1 build (no prover appended)", out_arg + refuse + pre_f1 + state,
                 "followed by the --prover it was given"),
                ("ignores --parent-state", out_arg + proven + state, "did not refuse a malformed --parent-state file"),
                ("writes no state", out_arg + refuse + proven, "wrote no state.json whose digest is the proven journal's"),
                ("the chain build's behaviour", out_arg + refuse + proven + state, None)):
            with self.subTest(stand_in=name):
                crown.write_text("#!/bin/sh\n" + layout + body)
                _, g = self.gates(t, "--bridge-bin", str(bridge), "--programs31", str(p31))
                self.assertNotIn("realblocks-crown reads LEZ layout", g["bridge-binaries"][1])
                if said:
                    self.assertIn(said, g["bridge-binaries"][1])
                else:   # (the stand-in is still not an ELF build, which the ELF check says)
                    for phrase in ("not the chain build", "does not re-derive", "could not be checked"):
                        self.assertNotIn(phrase, g["bridge-binaries"][1])
        _, g = self.gates(t, "--web", str(bad_web))
        self.assertEqual(g["web"][0], "FAIL")
        self.assertIn("no build/index.html", g["web"][1])
        _, g = self.gates(t, "--web", str(dirs_web))
        self.assertEqual(g["web"][0], "FAIL")
        self.assertIn("no explorer/index.html (a regular file)", g["web"][1])
        _, g = self.gates(t, "--web", str(empty_web))
        self.assertEqual(g["web"][0], "FAIL")
        self.assertIn("build/index.html is empty", g["web"][1])

        self.assertNotIn("ferrata_attestor reads", g["bridge-binaries"][1])
        ran = self.d / "ferrata-ran"
        (art / "ferrata").write_text(f"#!/bin/sh\ntouch '{ran}'\necho '{{\"result\": {{\"public\": [{{\"initialKey\": null}}]}}}}'\n")
        _, g = self.gates(t, "--art", str(art))   # an unrecorded ferrata is not run (review round 4)
        self.assertFalse(ran.exists())
        self.assertNotIn("not a v0.4.0 build", g["host-binaries"][1])
        rec = t / self.gates_module().FERRATA_BUILD_RECORD
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(hashlib.sha256((art / "ferrata").read_bytes()).hexdigest() + "  ./tools-v040/ferrata\n")
        _, g = self.gates(t, "--art", str(art))
        self.assertTrue(ran.exists())
        self.assertIn("not a v0.4.0 build", g["host-binaries"][1])
        self.assertIn("logs/tests.log does not show flow::tests::", g["host-binaries"][1])
        # k29 M-1: neither the printed line nor a comment containing it substitutes for this exact build's passing test.
        key = "00" + "ab" * 32
        for marker, refused in (("", True), ("# its journal written to\n", False)):
            with self.subTest(release_marker=marker.strip() or "absent"):
                (art / "ferrata").write_text(f"#!/bin/sh\n{marker}echo '{{\"result\": {{\"public\": [{{\"initialKey\": \"{key}\"}}]}}}}'\n")
                rec.write_text(hashlib.sha256((art / "ferrata").read_bytes()).hexdigest() + "  ./tools-v040/ferrata\n")
                _, g = self.gates(t, "--art", str(art))
                self.assertEqual(g["host-binaries"][0], "FAIL", g["host-binaries"][1])
                self.assertNotIn("not a v0.4.0 build", g["host-binaries"][1])
                self.assertEqual("writes no release journal" in g["host-binaries"][1], refused, g["host-binaries"][1])
                self.assertIn("logs/tests.log does not show flow::tests::", g["host-binaries"][1])
        log = rec.parent / "logs/tests.log"
        log.parent.mkdir()
        log.write_text("     Running unittests src/lib.rs (target/debug/deps/ferrata_cli-test)\n\nrunning 1 tests\n"
                       "test flow::tests::an_unrelated_test ... ok\n\ntest result: ok. 1 passed; 0 failed;\n")
        _, g = self.gates(t, "--art", str(art))
        self.assertIn("a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it", g["host-binaries"][1])
        self.assertIn("needs a rerun with that test named", g["host-binaries"][1])
        log.write_text("     Running unittests src/lib.rs (target/debug/deps/ferrata_cli-test)\n\nrunning 1 tests\n"
                       "test flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it ... ok\n"
                       + "".join(f"test {name} ... ok\n" for _, name in self.gates_module().RELAYER_FIX_TESTS)
                       + f"\ntest result: ok. {1 + len(self.gates_module().RELAYER_FIX_TESTS)} passed; 0 failed;\n")
        # (and the relayer's C-18 to C-22 tests, which relayer_fixes_problem requires)
        # k51 M-1 / PRIOR Medium 1: the record's own source must contain the named test's exact rc3-bytes assertion:
        # no logs/info.log, or v040-box-builds-2's 9917e26c source, is refused; HEAD's fixed source is not.
        _, g = self.gates(t, "--art", str(art))
        self.assertIn("logs/info.log does not name the commit", g["host-binaries"][1])
        info = rec.parent / "logs/info.log"
        info.write_text("commit 9917e26c86e5600d5353e3a598217f6a9e376003\n")
        _, g = self.gates(t, "--art", str(art))
        self.assertIn("cli/src/flow.rs at 9917e26c does not have", g["host-binaries"][1])
        self.assertIn("exact rc3-bytes assertion", g["host-binaries"][1])
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
        info.write_text(f"commit {head}\n")
        # and the line the record's build.sh writes for the archive it unpacked: HEAD's own (build_archive_problem)
        info.write_text(info.read_text() + f"src.tar sha256 {archive_sha256(head)} (git get-tar-commit-id: {head})\n")
        # and the build.sh that ran, committed beside the record, with its sha256 in info.log (build_script_problem)
        (rec.parent / "build.sh").write_text("#!/usr/bin/env bash\n# a stand-in for the record's script\n")
        info.write_text(info.read_text() + f"build.sh sha256 {hashlib.sha256((rec.parent / 'build.sh').read_bytes()).hexdigest()}\n")
        _, g = self.gates(t, "--art", str(art))
        self.assertNotIn("logs/tests.log", g["host-binaries"][1])
        self.assertNotIn("logs/info.log", g["host-binaries"][1])
        self.assertNotIn("built and tested at", g["host-binaries"][1])
        self.assertNotIn("writes no release journal", g["host-binaries"][1])
        # Changing even a recorded stand-in without updating SHA256SUMS keeps the exact-hash evidence from applying.
        (art / "ferrata").write_bytes((art / "ferrata").read_bytes() + b"# changed\n")
        changed_sha = hashlib.sha256((art / "ferrata").read_bytes()).hexdigest()
        _, g = self.gates(t, "--art", str(art))
        self.assertIn(f"staged ferrata sha256 {changed_sha} is not in", g["host-binaries"][1])
        marker = re.search(r'^RELEASE_META_LINE = b"([^"]+)"$', GATES.read_text(), re.M).group(1)
        self.assertIn(marker, (ROOT / "cli/src/flow.rs").read_text(), "the gate's marker is the line the CLI prints")
        rec.unlink()
        # ELF files that no committed build record names, or whose sha256 is not the recorded one
        for name in ("ferrata-day1", "ferrata-updater"):
            (art / name).write_bytes(b"\x7fELF" + name.encode())
        record = t / "lez/results/v0.4.0/host-binaries.sha256"
        record.write_text(hashlib.sha256(b"\x7fELFanother build").hexdigest() + "  ferrata-updater\n")
        _, g = self.gates(t, "--art", str(art))
        self.assertIn("no committed build record names ferrata-day1", g["host-binaries"][1])
        self.assertIn("ferrata-updater is not a recorded v0.4.0 build", g["host-binaries"][1])
        record.write_text(hashlib.sha256(b"\x7fELFferrata-updater").hexdigest() + "  ./tools/ferrata-updater\n")
        _, g = self.gates(t, "--art", str(art))
        self.assertNotIn("ferrata-updater", g["host-binaries"][1])
        self.assertTrue(rec)  # the record exists for the comparison above

    def test_committed_release_journal_record(self):
        """The exact hash and the named passing unit test are in one committed build record; omissions are refused."""
        gate = runpy.run_path(str(GATES))
        check = gate["release_journal_problem"]
        record = ROOT / gate["FERRATA_BUILD_RECORD"]
        line = next(l for l in record.read_text().splitlines() if l.endswith("/ferrata"))
        ferrata_sha = line.split()[0]
        # Its hash and the named passing test are there, and it was built and tested at a commit that has f06af1af (the
        # test compares the rc3 build's bytes written out): accepted.
        self.assertEqual(gate["FERRATA_BUILD_RECORD"], "cli/results/v040-box-builds-5/SHA256SUMS")
        self.assertIsNone(check(str(ROOT), ferrata_sha))
        notes = []  # the ancestry, read at the commits that replaced both recorded ids in the history rewrite
        self.assertIsNone(check(str(ROOT), ferrata_sha, notes))
        built = (ROOT / gate["FERRATA_BUILD_INFO"]).read_text().split()[1]
        self.assertIn(f"{gate['RELEASE_JOURNAL_TEST_SINCE'][:8]} is an ancestor of {built[:8]}", notes[0])
        unrecorded = ("0" if ferrata_sha[0] != "0" else "1") + ferrata_sha[1:]
        self.assertIn(f"staged ferrata sha256 {unrecorded} is not in", check(str(ROOT), unrecorded))
        # v040-box-builds-2, kept as history, in the gate's record place: its hash and passing test are there too, but
        # its source at 9917e26c predates the literal rc3-bytes assertion (f06af1af), so it stays refused (k51 M-1).
        old = self.d / "release-record-2"
        old_record = old / gate["FERRATA_BUILD_RECORD"]
        old_record.parent.parent.mkdir(parents=True)
        shutil.copytree(ROOT / "cli/results/v040-box-builds-2", old_record.parent)
        old_sha = next(l for l in old_record.read_text().splitlines() if l.endswith("/ferrata")).split()[0]
        self.assertNotEqual(old_sha, ferrata_sha)
        old_source = check(str(old), old_sha) or ""
        self.assertIn("cli/src/flow.rs at 9917e26c does not have", old_source)
        self.assertIn("exact rc3-bytes assertion", old_source)

        t = self.d / "release-record"
        copied = t / gate["FERRATA_BUILD_RECORD"]
        copied.parent.parent.mkdir(parents=True)
        shutil.copytree(record.parent, copied.parent)
        log = copied.parent / "logs/tests.log"
        original = log.read_text()
        test_name = gate["RELEASE_JOURNAL_TEST"]
        self.assertIn(f"test {test_name} ... ok", original, "the committed log must name the test; do not invent it")
        log.write_text(original.replace(f"test {test_name} ... ok", f"test {test_name} ... FAILED"))
        self.assertIn("needs a rerun with that test named", check(str(t), ferrata_sha))
        log.write_text(original.replace(f"test {test_name} ... ok\n", ""))
        self.assertIn("needs a rerun with that test named", check(str(t), ferrata_sha))
        log.unlink()
        self.assertIn("logs/tests.log does not show", check(str(t), ferrata_sha))
        # A build commit git does not know is refused as unchecked, not as one before f06af1af.
        log.write_text(original)
        info = copied.parent / "logs/info.log"
        info.write_text("commit " + "0" * 40 + "\n" + info.read_text().split("\n", 1)[1])
        self.assertIn("cannot be checked: it is not a commit of this repository", check(str(t), ferrata_sha) or "")

    def test_clients_record_needs_relayer_fixes_c18_to_c22(self):
        """The clients' build record's library session must show the tests internal review names for the relayer's
        C-18 to C-22 passing: the committed record (build-5) does; build-4, built before them, is refused in the record's
        place, also by the gate itself; one test missing, failed, or a session that did not pass is refused."""
        m = self.gates_module()
        self.assertIsNone(m.relayer_fixes_problem(str(ROOT)))
        empty = self.d / "c18-no-art"
        empty.mkdir()
        status, detail = m.gate_host_binaries(str(ROOT), SimpleNamespace(art=str(empty), scratch=str(self.d)))
        self.assertNotIn("C-18 to C-22", detail)
        record = os.path.dirname(m.FERRATA_BUILD_RECORD)
        old = self.d / "c18-record-4"
        shutil.copytree(ROOT / "cli/results/v040-box-builds-4", old / record)
        refused = m.relayer_fixes_problem(str(old)) or ""
        self.assertIn("C-18 to C-22", refused)
        for fix, name in m.RELAYER_FIX_TESTS:
            self.assertIn(f"{fix} {name}", refused)
        status, detail = m.gate_host_binaries(str(old), SimpleNamespace(art=str(empty), scratch=str(self.d)))
        self.assertEqual(status, "FAIL")
        self.assertIn("C-18 to C-22", detail)
        t = self.d / "c18-record-5"
        shutil.copytree(ROOT / record, t / record)
        log = t / m.FERRATA_TEST_LOG
        original = log.read_text()
        fix, name = m.RELAYER_FIX_TESTS[2]
        line = f"test {name} ... ok"
        self.assertIn(line, original)
        result = re.search(r"(?m)^test result: ok\. (\d+) passed; 0 failed;", original).group(0)
        for case, text in (("missing", original.replace(line + "\n", "")),
                           ("failed", original.replace(line, f"test {name} ... FAILED")),
                           ("session not passed", original.replace(result, result.replace("ok.", "FAILED.", 1))),
                           ("an ok line echoed before a failed verdict",
                            original.replace(result, result + "\n" + result.replace("ok.", "FAILED.", 1))),
                           ("no library session", original.replace("Running unittests src/lib.rs", "Running something else"))):
            with self.subTest(case=case):
                log.write_text(text)
                self.assertIn("C-18 to C-22", m.relayer_fixes_problem(str(t)) or "")
        log.write_text(original)
        self.assertIsNone(m.relayer_fixes_problem(str(t)))

    def test_clients_record_needs_internal_review_c8(self):
        """The clients' build record's commit must have internal review C-8 in ferrata's source (the chain id required,
        checked before each send and signed into it; lez-040-sec): the committed v040-box-builds-5, built at 64a93fdc,
        passes; v040-box-builds-3, built at e93fe010 before it and kept as history, is refused in the record's place,
        also by the gate itself; a record built at this tree's HEAD passes; a commit unknown here or no info.log is
        refused; a line missing from its function, or present only in another function, is refused."""
        m = self.gates_module()
        self.assertIsNone(m.chain_pin_problem(str(ROOT)))
        empty = self.d / "c8-no-art"
        empty.mkdir()
        status, detail = m.gate_host_binaries(str(ROOT), SimpleNamespace(art=str(empty), scratch=str(self.d)))
        self.assertEqual(status, "FAIL")   # no binaries staged, but nothing about the record
        self.assertNotIn("internal review C-8", detail)
        old = self.d / "c8-record-3"
        shutil.copytree(ROOT / "cli/results/v040-box-builds-3", old / os.path.dirname(m.FERRATA_BUILD_RECORD))
        refused = m.chain_pin_problem(str(old)) or ""
        self.assertIn("was built at e93fe010", refused)
        self.assertIn("does not have internal review C-8", refused)
        status, detail = m.gate_host_binaries(str(old), SimpleNamespace(art=str(empty), scratch=str(self.d)))
        self.assertEqual(status, "FAIL")
        self.assertIn("does not have internal review C-8", detail)
        t = self.d / "c8-record"
        info = t / m.FERRATA_BUILD_INFO
        info.parent.mkdir(parents=True)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
        info.write_text(f"commit {head}\n")
        self.assertIsNone(m.chain_pin_problem(str(t)))
        (rel, function, wanted), rest = m.CHAIN_PIN_SOURCE[0], m.CHAIN_PIN_SOURCE[1:]
        for label, source in (("a line HEAD does not have", ((rel, function, wanted + ("let never = 0;",)),) + rest),
                              ("the lines in another function", ((rel, "require_chain", wanted),) + rest)):
            with self.subTest(case=label), mock.patch.object(m, "CHAIN_PIN_SOURCE", source):
                self.assertIn("does not have internal review C-8", m.chain_pin_problem(str(t)) or "")
        # Comments and wrapping (a second reviewer): HEAD's eth.rs edited; a commented-out or cfg-disabled statement is
        # refused, a rewrapped one is accepted.
        sources = {r: subprocess.run(["git", "show", f"HEAD:{r}"], cwd=ROOT, capture_output=True, text=True,
                                     check=True).stdout for r in ("cli/src/eth.rs", "cli/src/main.rs")}
        check = "    require_chain(p, expected_chain_id).await?;\n"
        for label, edit, accepted in (
                ("the chain check in a block comment", lambda e: e.replace(check, "    /* " + check.strip() + " */\n"), False),
                ("the chain check in a nested block comment", lambda e: e.replace(check, "    /* /* x */\n" + check).replace(
                    "    // Signed for the pinned chain", "    */\n    // Signed for the pinned chain"), False),
                ("send under #[cfg(any())]", lambda e: e.replace("pub async fn send(", "#[cfg(any())]\npub async fn send("),
                 False),
                ("the send statement rewrapped", lambda e: e.replace("let pending = p.send_transaction(",
                                                                     "let pending =\n        p.send_transaction("), True),
                ("the chain check after the send", lambda e: e.replace(check, "").replace(
                    "    Ok(receipt)\n}", "    " + check.strip() + "\n    Ok(receipt)\n}", 1), False),
                ("send closing on a commented brace, the statements in the next function", lambda e: e.replace(
                    check, "").replace("let pending = p.send_transaction(tx.with_chain_id(expected_chain_id))",
                                       "let pending = p.send_transaction(tx)").replace(
                    "    Ok(receipt)\n}\n", "    Ok(receipt)\n} // send\n\nasync fn after() {\n" + check
                    + "    let pending = p.send_transaction(tx.with_chain_id(expected_chain_id));\n}\n", 1), False)):
            edited = edit(sources["cli/src/eth.rs"])
            self.assertNotEqual(edited, sources["cli/src/eth.rs"], label)
            fake = {"cli/src/eth.rs": edited, "cli/src/main.rs": sources["cli/src/main.rs"]}
            with self.subTest(case=label), \
                    mock.patch.object(m, "run", side_effect=lambda cmd, **kw: (0, fake[cmd[-1].split(":", 1)[1]])):
                self.assertEqual(m.chain_pin_problem(str(t)) is None, accepted, m.chain_pin_problem(str(t)))
        info.write_text("commit " + "0" * 40 + "\n")
        self.assertIn("cannot be checked for internal review C-8", m.chain_pin_problem(str(t)) or "")
        info.unlink()
        self.assertIn("does not name the commit", m.chain_pin_problem(str(t)) or "")

    def test_build_steps_record(self):
        """The clients' build record's logs/steps.txt shows every build step exiting 0, then ALL PASSED (k29 L-2); a
        failed, skipped, missing or reordered step, a missing verdict or a missing log is refused, in the gate too."""
        gate = runpy.run_path(str(GATES))
        check = gate["build_steps_problem"]
        self.assertIsNone(check(str(ROOT)))
        t = self.d / "steps-record"
        steps = t / gate["FERRATA_BUILD_STEPS"]
        steps.parent.mkdir(parents=True)
        original = (ROOT / gate["FERRATA_BUILD_STEPS"]).read_text()
        lines = original.splitlines()
        self.assertEqual(lines[-1], "ALL PASSED")
        self.assertEqual([l.split()[0] for l in lines[:-1]], list(gate["BUILD_STEPS"]))
        checks = next(l for l in lines if l.startswith("checks exit 0 "))
        tools = next(l for l in lines if l.startswith("tools exit 0 "))
        for case, text in (("as committed", original),
                           ("a step failed", original.replace(checks, checks.replace("exit 0", "exit 1", 1))),
                           ("failed, verdict kept", original.replace(checks, checks.replace("exit 0", "exit 1", 1))
                            .replace("ALL PASSED", "FAILED: checks")),
                           ("a step skipped", original.replace(tools, "tools skipped (archive failed or was skipped)")),
                           ("a step missing", original.replace(checks + "\n", "")),
                           ("steps reordered", original.replace(tools + "\n", "").replace("ALL PASSED", tools + "\nALL PASSED")),
                           ("no verdict", original.replace("ALL PASSED\n", "")),
                           ("an empty log", "")):
            with self.subTest(case=case):
                steps.write_text(text)
                self.assertEqual(check(str(t)) is None, case == "as committed", check(str(t)))
        steps.unlink()
        self.assertIn("logs/steps.txt does not show the build's steps", check(str(t)))
        # the gate itself: the committed record's steps pass; a failed step's log turns host-binaries into a FAIL
        art = self.d / "steps-art"
        art.mkdir()
        _, g = self.gates(ROOT, "--only", "host-binaries", "--art", str(art))
        self.assertNotIn("logs/steps.txt", g["host-binaries"][1])
        shutil.copytree(ROOT / os.path.dirname(gate["FERRATA_BUILD_RECORD"]), t / os.path.dirname(gate["FERRATA_BUILD_RECORD"]),
                        dirs_exist_ok=True)
        steps.write_text(original.replace(checks, checks.replace("exit 0", "exit 1", 1)))
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        self.assertIn("logs/steps.txt does not show the build's steps", g["host-binaries"][1])

    # `git archive 9ee0aabd` as the build box recorded it before the history rewrite of 30 November 2026
    # (cli/results/v040-box-builds-4, kept as history): a commit whose id the rewrite changed but not its tree.
    # v040-box-builds-3's e93fe010 (kept as history) had a tree the rewrite changed (a test's scratch folder name), so its
    # archive cannot be re-derived here.
    ARCHIVED_BEFORE_REWRITE = ("9ee0aabdb84dcf615507a2d927fdd97ae9e74d67",
                               "9dafb1a416ecfa698af616a9b97cee5f0400b0086b719372a0ba762dc3d079cc")

    def archive_fixture(self, gate, name):
        """A copy of the committed clients' record whose info.log names ARCHIVED_BEFORE_REWRITE's commit and archive."""
        record = os.path.dirname(gate["FERRATA_BUILD_RECORD"])
        t = self.d / name
        shutil.copytree(ROOT / record, t / record)
        info = t / gate["FERRATA_BUILD_INFO"]
        lines = info.read_text().split("\n")
        commit, digest = self.ARCHIVED_BEFORE_REWRITE
        lines[0] = f"commit {commit}"
        lines = [f"src.tar sha256 {digest} (git get-tar-commit-id: {commit})" if gate["ARCHIVE_LINE"].fullmatch(l.strip())
                 else l for l in lines]
        info.write_text("\n".join(lines))
        return t

    def test_build_archive_record_after_the_rewrite(self):
        """A commit the history rewrite replaced is archived at its new id with the recorded id written back: an archive
        recorded before the rewrite matches when the rewrite left the tree whole (9ee0aabd: build-4's record, kept as
        history, in the record's place), and build-3's record in the record's place, whose tree the rewrite changed
        (e93fe010), is refused and says why; the committed record (build-5) names a commit of the rewritten history."""
        gate = runpy.run_path(str(GATES))
        check = gate["build_archive_problem"]
        commit, _ = self.ARCHIVED_BEFORE_REWRITE
        self.assertNotEqual(gate["rewritten"](commit), commit, "9ee0aabd is listed in docs/history-map.tsv")
        built4 = self.d / "archive-build-4"
        shutil.copytree(ROOT / "cli/results/v040-box-builds-4", built4 / os.path.dirname(gate["FERRATA_BUILD_RECORD"]))
        self.assertEqual((built4 / gate["FERRATA_BUILD_INFO"]).read_text().split()[1], commit)
        self.assertIsNone(check(str(built4)))
        committed = (ROOT / gate["FERRATA_BUILD_INFO"]).read_text().split()[1]
        self.assertEqual(gate["rewritten"](committed), committed)
        self.assertIsNone(check(str(ROOT)))
        self.assertIsNone(check(str(self.archive_fixture(gate, "archive-before-rewrite"))))
        t = self.d / "archive-build-3"
        shutil.copytree(ROOT / "cli/results/v040-box-builds-3", t / os.path.dirname(gate["FERRATA_BUILD_RECORD"]))
        problem = check(str(t)) or ""
        built = (t / gate["FERRATA_BUILD_INFO"]).read_text().split()[1]
        self.assertTrue(built.startswith("e93fe010"), built)
        self.assertIn("cannot be re-derived after the history rewrite", problem)
        self.assertIn(f"{built[:8]} is now {gate['rewritten'](built)[:8]}", problem)
        self.assertIn("the rewrite changed this commit's tree, or the record's build did not unpack it", problem)
        # without the map the old id is read as it is: a clone of the rewritten history (CI's checkout) has none of the
        # old objects, so the record cannot be archived; a clone that still holds them (fetched before the rewrite)
        # archives the old commit itself, as the build box did
        old_here = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=gate["GATES_REPO"],
                                  capture_output=True, timeout=60).returncode == 0
        with mock.patch.dict(gate["build_archive_problem"].__globals__, {"HISTORY_MAP_FILE": os.devnull}):
            problem = check(str(self.archive_fixture(gate, "archive-no-map")))
        if old_here:
            self.assertIsNone(problem)
        else:
            self.assertIn("cannot be archived here", problem or "")

    def test_history_map_read_as_verify_reads_it(self):
        """The gate's reader of docs/history-map.tsv takes CRLF lines and refuses what verify.py's refuses: a row not
        two full ids, an old id twice, an id mapped to itself, a chain."""
        gate = runpy.run_path(str(GATES))
        rows, env = gate["history_rows"], gate["history_rows"].__globals__
        a, b, c = "a" * 40, "b" * 40, "c" * 40
        path = self.d / "history-map.tsv"
        with mock.patch.dict(env, {"HISTORY_MAP_FILE": str(path)}):
            path.write_text(f"# why\r\n{a}\t{b}\r\n")
            self.assertEqual(rows(), {a: b})
            self.assertEqual(gate["rewritten"](a), b)
            self.assertEqual(gate["rewritten"](c), c)
            for text in (f"{a} {b}\n", f"{a[:12]}\t{b}\n", f"{a}\t{a}\n", f"{a}\t{b}\n{a}\t{c}\n",
                         f"{a}\t{b}\n{b}\t{c}\n", f"{a.upper()}\t{b}\n"):
                with self.subTest(text=text):
                    path.write_text(text)
                    with self.assertRaises(ValueError):
                        rows()
        with mock.patch.dict(env, {"HISTORY_MAP_FILE": str(self.d / "no-such-map.tsv")}):
            self.assertEqual(rows(), {})
        self.assertGreater(len(rows()), 0, "the committed map")

    def test_build_archive_record(self):
        """The clients' build record binds its commit (logs/info.log's first line) to the archive its build unpacked: the
        committed record (build-5) passes, and so does it with build-4's commit and archive, a commit the history
        rewrite left whole (ARCHIVED_BEFORE_REWRITE); an edited
        first line, both commits edited, another digest, an unknown commit or no archive line are refused, and so is
        build-2 in the record's place with only its first line changed to the committed record's commit (a second
        reviewer's case: the release-journal check alone accepts it)."""
        gate = runpy.run_path(str(GATES))
        check, line = gate["build_archive_problem"], gate["ARCHIVE_LINE"]
        self.assertIsNone(check(str(ROOT)))
        base = self.archive_fixture(gate, "archive-base")  # the committed record as ARCHIVED_BEFORE_REWRITE writes it
        self.assertIsNone(check(str(base)))
        record = os.path.dirname(gate["FERRATA_BUILD_RECORD"])
        t = self.archive_fixture(gate, "archive-record")
        info = t / gate["FERRATA_BUILD_INFO"]
        original = info.read_text()
        first, rest = original.split("\n", 1)
        commit = first.split()[1]
        digest = next(m.group(1) for m in map(line.fullmatch, original.splitlines()) if m)
        old = "9917e26c86e5600d5353e3a598217f6a9e376003"
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=60,
                              check=True).stdout.strip()
        self.assertEqual(gate["rewritten"](head), head)
        for case, text, said in (
                ("first line edited", f"commit {old}\n{rest}", "does not record the archive"),
                ("both commits edited", original.replace(commit, old),
                 f"cannot be re-derived after the history rewrite of 30 November 2026: {old[:8]} is now "
                 f"{gate['rewritten'](old)[:8]}"),
                ("both commits a commit the rewrite did not replace", original.replace(commit, head),
                 f"`git archive {head[:8]}` here has sha256"),
                ("another digest", original.replace(digest, "0" * 64), f"here has sha256 {digest}"),
                ("an unknown commit", original.replace(commit, "0" * 40), "cannot be archived here"),
                ("no archive line", "".join(l + "\n" for l in original.splitlines() if not line.fullmatch(l)),
                 "does not record the archive"),
                ("a second archive line", original + f"src.tar sha256 {'0' * 64} (git get-tar-commit-id: {commit})\n",
                 "does not record the archive")):
            with self.subTest(case=case):
                info.write_text(text)
                self.assertIn(said, check(str(t)) or "")
        shutil.rmtree(t / record)
        shutil.copytree(ROOT / "cli/results/v040-box-builds-2", t / record)
        info.write_text(f"commit {commit}\n" + info.read_text().split("\n", 1)[1])
        old_sha = next(l for l in (t / gate["FERRATA_BUILD_RECORD"]).read_text().splitlines() if l.endswith("/ferrata"))
        self.assertIsNone(gate["release_journal_problem"](str(t), old_sha.split()[0]))
        self.assertIn("does not record the archive", check(str(t)) or "")
        art = self.d / "archive-art"
        art.mkdir()
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn("does not record the archive", g["host-binaries"][1])
        # git's variables and settings from the caller's environment (another GIT_DIR too) and the user's attributes do
        # not change the archive checked
        attrs = self.d / "xdg/git"
        attrs.mkdir(parents=True)
        (attrs / "attributes").write_text("*.md export-ignore\n* text eol=crlf\n")
        with mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "tar.umask", "GIT_CONFIG_VALUE_0": "0",
                                          "GIT_CONFIG_KEY_1": "core.autocrlf", "GIT_CONFIG_VALUE_1": "true",
                                          "GIT_CONFIG_PARAMETERS": "'tar.umask'='0'", "XDG_CONFIG_HOME": str(self.d / "xdg"),
                                          "HOME": str(self.d / "xdg"), "GIT_DIR": str(self.d / "no-such-repository")}):
            self.assertIsNone(check(str(base)))

    def test_build_archive_record_cannot_be_verified(self):
        """The repository's own info/attributes would change the archive: not verified (and the record not blamed); a git
        that does not finish is stopped at the deadline and the record is not checked."""
        m = self.gates_module()
        clone = self.d / "attributes-clone.git"
        subprocess.run(["git", "clone", "--quiet", "--shared", "--bare", str(ROOT), str(clone)], check=True,
                       capture_output=True, timeout=120, env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull,
                                                                  GIT_CONFIG_NOSYSTEM="1"))
        (clone / "info").mkdir(exist_ok=True)
        (clone / "info/attributes").write_text("# comment only\n")
        # the repository's own configuration of what an archive holds is overridden, not taken
        for key, value in (("tar.umask", "0077"), ("core.autocrlf", "true")):
            subprocess.run(["git", "-C", str(clone), "config", key, value], check=True, capture_output=True, timeout=30)
        base = self.archive_fixture({k: getattr(m, k) for k in ("FERRATA_BUILD_RECORD", "FERRATA_BUILD_INFO",
                                                                 "ARCHIVE_LINE")}, "archive-attributes")
        with mock.patch.object(m, "GATES_REPO", str(clone)):
            self.assertIsNone(m.build_archive_problem(str(base)))
            (clone / "info/attributes").write_text("*.md export-ignore\n")
            self.assertIn("cannot be verified here", m.build_archive_problem(str(ROOT)) or "")
        fake = self.d / "fake-git-bin"
        fake.mkdir()
        (fake / "git").write_text("#!/bin/sh\ncase \"$*\" in *archive*) exec sleep 30 ;; *) exit 1 ;; esac\n")
        (fake / "git").chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{fake}:{os.environ['PATH']}"}), \
                mock.patch.object(m, "GIT_ARCHIVE_TIMEOUT", 1):
            started = __import__("time").monotonic()
            problem = m.build_archive_problem(str(ROOT))
            self.assertLess(__import__("time").monotonic() - started, 20)
        self.assertIn("did not finish within 1 s here", problem or "")

    def test_build_script_record(self):
        """logs/info.log names the committed build.sh's sha256 as the script that ran; another script or none is refused."""
        gate = runpy.run_path(str(GATES))
        check = gate["build_script_problem"]
        self.assertIsNone(check(str(ROOT)))
        record = os.path.dirname(gate["FERRATA_BUILD_RECORD"])
        t = self.d / "script-record"
        shutil.copytree(ROOT / record, t / record)
        script = t / gate["FERRATA_BUILD_SCRIPT"]
        script.write_text(script.read_text() + "# changed after the run\n")
        self.assertIn("does not name the committed", check(str(t)) or "")
        art = self.d / "script-art"
        art.mkdir()
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn("does not name the committed", g["host-binaries"][1])
        shutil.copy(ROOT / gate["FERRATA_BUILD_SCRIPT"], script)
        self.assertIsNone(check(str(t)))
        info = t / gate["FERRATA_BUILD_INFO"]
        info.write_text("".join(l + "\n" for l in info.read_text().splitlines() if not l.startswith("build.sh sha256 ")))
        self.assertIn("no build.sh sha256 line", check(str(t)) or "")


def archive_sha256(commit):
    """sha256 of this repository's `git archive --format=tar COMMIT`, git's user and system configuration left out."""
    h = hashlib.sha256()
    with subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=ROOT, stdout=subprocess.PIPE,
                          env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")) as p:
        for chunk in iter(lambda: p.stdout.read(1 << 20), b""):
            h.update(chunk)
        assert p.wait(timeout=300) == 0
    return h.hexdigest()


if __name__ == "__main__":
    unittest.main(verbosity=1)
