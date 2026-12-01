#!/usr/bin/env python3
"""The v0.4.1 mode of deploy/testnet/v040-gates.py (--tag v0.4.1): the gates of V041-REDEPLOY.md against this tree's
v0.4.1 records, the records it does not have yet, tampered copies, and the v0.4.0 mode unchanged.

    python3 -I deploy/testnet/tests/test_v041_gates.py

- On this tree, as of today: the selector and the v0.4.1 program records pass; the gates whose artifacts were not
  given are NOT CHECKED; and every gate whose record or pin the redeploy has not made yet FAILs naming what is
  missing (the deploy scripts' and the day-one kit's v0.4.1 pins, the clients' v0.4.1 build record, the v0.4.1 fork
  rehearsal, CI's v0.4.1 attest record, the gas-drop setup's tag, the v0.4.1 round trip, the site's zone pins).
- Tampered trees: a v0.4.0 id where a v0.4.1 one belongs (deploy_core.py's LEZ041_BRIDGES, the v0.4.1 record's
  bridge row, a rehearsal configuration naming v0.4.0's bridge), a widened v0.4.0 pairing set, a loader-cap guard
  removed or left inert, a round-trip record that is only a directory, and a zone pin no client reads.
- Without --tag (and with --tag v0.4.0) the script's output and exit status are what they are today, gate for gate.
Nothing leaves this machine, nothing runs `aws`, scratch stays in .scratch/.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / ".scratch"
GATES = TESTNET / "v040-gates.py"
# lez/results/v0.4.0/ids-v0.4.0.tsv and lez/results/v0.4.1/ids-v0.4.1.tsv: {guest: (image id, sha256)}


def tsv(tag):
    out = {}
    for line in (ROOT / f"lez/results/{tag}/ids-{tag}.tsv").read_text().splitlines()[1:]:
        c = line.split("\t")
        out[c[0]] = (c[1], c[2])
    return out


class Temporary(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        import tempfile
        self.temp = tempfile.TemporaryDirectory(prefix="test-v041-gates-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def gates(self, root, *args, tag="v0.4.1"):
        """v040-gates.py over `root` (a tree or this one): (exit status, {gate: (status, detail)})."""
        argv = [sys.executable, "-I", str(GATES), "--root", str(root), "--tag", tag, "--json", *args]
        r = subprocess.run(argv, capture_output=True, text=True, timeout=580)
        return r.returncode, {g["gate"]: (g["status"], g["detail"]) for g in json.loads(r.stdout)}

    def tree(self):
        """A tree with the files the v0.4.1 gates read (their copies; each case then breaks one)."""
        t = self.d / "tree"
        # the selector gate runs lez-select.sh's own test: a link to this tree's, which then tests this tree's
        # selector and manifests (the test finds them from its resolved path)
        (t / "lez/scripts").mkdir(parents=True)
        shutil.copy(ROOT / "lez/scripts/lez-select.sh", t / "lez/scripts/lez-select.sh")
        (t / "lez/scripts/test_lez_select.py").symlink_to(ROOT / "lez/scripts/test_lez_select.py")
        shutil.copytree(ROOT / "lez/lockfiles", t / "lez/lockfiles")
        (t / "lez/results/v0.4.1").mkdir(parents=True)
        shutil.copy(ROOT / "lez/results/v0.4.1/ids-v0.4.1.tsv", t / "lez/results/v0.4.1/ids-v0.4.1.tsv")
        (t / "lez/results/v0.4.0").mkdir(parents=True)
        shutil.copy(ROOT / "lez/results/v0.4.0/ids-v0.4.0.tsv",
                    t / "lez/results/v0.4.0/ids-v0.4.0.tsv")   # the pairing compares both tags' bridge builds
        for rel in ("docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv", "docs/image-ids.md",
                    "deploy/testnet/deploy.sh", "deploy/testnet/deploy-programs.sh",
                    "deploy/testnet/deploy-extra-programs.sh", "deploy/testnet/web-config.py",
                    "deploy/testnet/host/bin/ferrata-gasdrop-setup", "lez/testnet04/day1.sh",
                    "vault/script/deploy_core.py"):
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, t / rel)
        return t


class ThisTree(Temporary):
    """The v0.4.1 mode on this tree, as of today: what passes, what is NOT CHECKED, and what fails naming the record
    the redeploy still has to make (V041-REDEPLOY.md)."""

    def test_as_of_today(self):
        rc, g = self.gates(ROOT)
        self.assertEqual(rc, 1)
        for name in ("selector", "guest-records", "rule-b-accepted"):
            self.assertEqual(g[name][0], "PASS", (name, g[name]))
        for name in ("programs", "host-binaries", "bridge-binaries", "web"):
            self.assertEqual(g[name][0], "NOT CHECKED", (name, g[name]))
        for name in ("publisher-pins", "post-f1-rehearsal", "private-attest", "gas-drop", "roundtrip-v041",
                     "zone-pins"):
            self.assertEqual(g[name][0], "FAIL", (name, g[name]))
        self.assertEqual(sorted(g), sorted(("selector", "guest-records", "programs", "publisher-pins", "host-binaries",
                                            "bridge-binaries", "rule-b-accepted", "post-f1-rehearsal",
                                            "private-attest", "gas-drop", "web", "roundtrip-v041", "zone-pins")))
        # each failure names what is missing, from the tree's records only
        self.assertIn("v0.4.1 is a selector tag", g["selector"][1])
        self.assertIn("15 LEZ programs", g["guest-records"][1])
        self.assertIn("ferrata_bridge_b1.bin", g["publisher-pins"][1])   # rc3's B1 bridge is what the tree pins today
        self.assertIn("no LEZ v0.4.1 clients' build record is committed", g["host-binaries"][1])
        self.assertIn("no v0.4.1 fork rehearsal recorded", g["post-f1-rehearsal"][1])
        self.assertNotIn("LEZ040_BRIDGES", g["post-f1-rehearsal"][1])    # the pairing itself passes
        self.assertIn("no e2e/runs/ci-sequencer-attest-v041/", g["private-attest"][1])
        self.assertIn("does not know LEZ v0.4.1", g["gas-drop"][1])
        self.assertIn("no e2e/runs/zone-bridge-v041/", g["roundtrip-v041"][1])
        self.assertIn("web-config.py does not know LEZ v0.4.1", g["zone-pins"][1])
        self.assertIn("nothing in the site's configuration can hold", g["zone-pins"][1])

    def test_the_gate_table_and_the_v040_only_flags(self):
        """The v0.4.1 mode keeps every v0.4.0 gate name and adds roundtrip-v041 and zone-pins; --only of a v0.4.1-only
        gate is refused by the v0.4.0 mode (as an unknown --always was), and the v0.4.1 mode refuses a v0.4.1 run of
        a gate it does not have (it has them all)."""
        rc, g = self.gates(ROOT, "--only", "roundtrip-v041")
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(g), ["roundtrip-v041"])
        for argv, tag in ((["--only", "roundtrip-v041"], "v0.4.0"), (["--only", "zone-pins"], "v0.4.0")):
            with self.subTest(argv=argv, tag=tag):
                r = subprocess.run([sys.executable, "-I", str(GATES), *argv, "--tag", tag], capture_output=True,
                                   text=True, timeout=580)
                self.assertEqual(r.returncode, 2)   # argparse's refusal, as an unknown --only always was
                self.assertIn("not a gate of the v0.4.0 mode", r.stderr)


class V040ModeUnchanged(Temporary):
    """Without --tag (and with --tag v0.4.0) the gates are the v0.4.0 ones with today's statuses and output."""

    def run_gates(self, *argv):
        return subprocess.run([sys.executable, "-I", str(GATES), *argv], capture_output=True, text=True, timeout=580)

    def test_no_flag_is_tag_v040(self):
        plain, tagged = self.run_gates(), self.run_gates("--tag", "v0.4.0")
        self.assertEqual((plain.returncode, plain.stdout, plain.stderr), (tagged.returncode, tagged.stdout, tagged.stderr))
        self.assertEqual(plain.returncode, 1)
        gates = [re.match(r"^(PASS|FAIL|NOT CHECKED) +([^ ]+) +(.*)$", l).groups() for l in plain.stdout.splitlines()]
        self.assertEqual([g[1] for g in gates], ["selector", "guest-records", "programs", "publisher-pins",
                                                 "host-binaries", "bridge-binaries", "rule-b-accepted",
                                                 "post-f1-rehearsal", "private-attest", "gas-drop", "web"])
        self.assertEqual([g[0] for g in gates], ["PASS", "PASS", "NOT CHECKED", "PASS", "NOT CHECKED", "NOT CHECKED",
                                                 "PASS", "PASS", "PASS", "PASS", "NOT CHECKED"])
        self.assertIn("(V040-REDEPLOY.md §2)", plain.stderr)
        self.assertIn("(V041-REDEPLOY.md)", self.run_gates("--tag", "v0.4.1").stderr)


class GuestRecords(Temporary):
    """guest-records on v0.4.1: the 15 programs of lez/results/v0.4.1/ids-v0.4.1.tsv, and the checkpoint guests and
    release_31 still the post-F-1 v0.4.0 ones (ADR 0067)."""

    def test_this_tree_passes(self):
        _, g = self.gates(ROOT, "--only", "guest-records")
        self.assertEqual(g["guest-records"][0], "PASS", g["guest-records"])

    def test_refusals(self):
        t = self.tree()
        ids = t / "lez/results/v0.4.1/ids-v0.4.1.tsv"
        rows = ids.read_text().splitlines()
        ids.write_text("\n".join(rows[:-1]) + "\n")   # a program short
        _, g = self.gates(t, "--only", "guest-records")
        self.assertEqual(g["guest-records"][0], "FAIL")
        self.assertIn("records 14 programs, not 15", g["guest-records"][1])
        ids.write_text("\n".join(rows) + "\n")
        ck = t / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv"
        ck.write_text("\n".join(l for l in ck.read_text().splitlines() if "checkpoint_b_lez040" not in l) + "\n")
        _, g = self.gates(t, "--only", "guest-records")
        self.assertIn("no post-F-1 v0.4.0 record of checkpoint_b_lez040", g["guest-records"][1])
        image_ids = t / "docs/image-ids.md"
        image_ids.write_text(re.sub(r"0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd", "0x" + "00" * 32,
                                    image_ids.read_text()))
        _, g = self.gates(t, "--only", "guest-records")
        self.assertIn("does not name release_31's id", g["guest-records"][1])


class PublisherPins(Temporary):
    """publisher-pins on v0.4.1: the tree's pins (which fail today, naming rc3's B1 bridge) and the loader-cap guard
    (LEZ #1165) the deploy scripts run before anything is planned or paid."""

    def test_this_tree_fails_naming_the_b1_bridge(self):
        _, g = self.gates(ROOT, "--only", "publisher-pins")
        self.assertEqual(g["publisher-pins"][0], "FAIL")
        for said in ("deploy.sh bundle packs", "ferrata_bridge_b1.bin", "publish writes", "day1.sh does not know "
                     "v0.4.1's ferrata_lez image"):
            self.assertIn(said, g["publisher-pins"][1])
        self.assertNotIn("loader caps", g["publisher-pins"][1])   # the guard itself is wired and passes

    def test_the_loader_cap_guard(self):
        t = self.tree()
        programs = t / "deploy/testnet/deploy-programs.sh"
        text = programs.read_text()
        self.assertIn("lez/scripts/load-limits.py", text)
        programs.write_text(re.sub(r"\n  if \[ \"\$LEZ_TAG\" = v0\.4\.1 \]; then\n.*?\n  fi\n", "\n", text,
                                   flags=re.S))
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("does not run lez/scripts/load-limits.py on LEZ v0.4.1", g["publisher-pins"][1])
        programs.write_text(text.replace("caps\" >&2; exit 1; }", "caps\" >&2; }"))   # the refusal left inert
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("keeps deploying when lez/scripts/load-limits.py refuses a program on v0.4.1",
                      g["publisher-pins"][1])
        programs.write_text(text)
        extra = t / "deploy/testnet/deploy-extra-programs.sh"
        extra.write_text(re.sub(r"\n  if \[ \"\$LEZ_TAG\" = v0\.4\.1 \]; then\n.*?\n  fi\n", "\n", extra.read_text(),
                                flags=re.S))
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("deploy-extra-programs.sh does not run lez/scripts/load-limits.py", g["publisher-pins"][1])
        # the guard running on another tag is refused too
        programs.write_text(text.replace('if [ "$LEZ_TAG" = v0.4.1 ]; then',
                                         'if [ "$LEZ_TAG" = v0.4.1 ] || [ "$LEZ_TAG" = v0.4.0 ]; then'))
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("runs its v0.4.1 loader-cap check on another tag", g["publisher-pins"][1])


class HostBinaries(Temporary):
    """host-binaries on v0.4.1: no clients' build record exists yet, so the gate fails naming it (NOT CHECKED without
    --art) and never passes on v0.4.0's record; a record that appears is held to the v0.4.0 gate's own checks."""

    def stand_ins(self, art):
        art.mkdir(parents=True, exist_ok=True)
        for name in ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata", "ferrata-relayer",
                     "ferrata-gasdrop", "seqnet-fund"):
            (art / name).write_bytes(b"\x7fELF stand-in " + name.encode())
        (art / "gasdrop.bin").write_bytes(b"\x7fELF gasdrop_31 stand-in")
        return art

    def sha(self, path):
        import hashlib
        return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()

    def test_not_checked_without_art(self):
        _, g = self.gates(ROOT, "--only", "host-binaries")
        self.assertEqual(g["host-binaries"][0], "NOT CHECKED")
        self.assertIn("give --art DIR (the v0.4.1 host binaries)", g["host-binaries"][1])
        self.assertIn("no LEZ v0.4.1 clients' build record is committed", g["host-binaries"][1])

    def test_a_v040_record_never_stands_for_v041(self):
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        self.assertIn("no LEZ v0.4.1 clients' build record is committed", g["host-binaries"][1])
        self.assertIn("ferrata is not a recorded v0.4.1 build", g["host-binaries"][1])
        # a staged ferrata that a v0.4.0 record does name: said so, not silently unmatched
        record = t / "cli/results/v040-box-builds-4/SHA256SUMS"
        record.parent.mkdir(parents=True)
        record.write_text(self.sha(art / "ferrata") + "  ./tools-v040/ferrata\n")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn("(it is a v0.4.0 build, named by the v0.4.0 records)", g["host-binaries"][1])

    def test_a_v041_record_is_held_to_its_own_checks(self):
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        record = t / "cli/results/v041-box-builds-1/SHA256SUMS"
        record.parent.mkdir(parents=True)
        record.write_text(self.sha(art / "ferrata") + "  ./tools-v041/ferrata\n")
        (record.parent / "logs").mkdir()
        (record.parent / "logs/info.log").write_text("commit " + "0" * 40 + "\n")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        for said in ("logs/steps.txt does not show the build's steps", "does not record the archive",
                     "no build.sh sha256 line", "cannot be checked for internal review C-8",
                     "logs/tests.log does not show"):
            self.assertIn(said, g["host-binaries"][1], said)
        self.assertIn("v041-box-builds-1", g["host-binaries"][1])


class PostF1Rehearsal(Temporary):
    """post-f1-rehearsal on v0.4.1: deploy_core.py pairs the v0.4.1 bridge build with the v0.4.0 checkpoint guests and
    FerrataVaultV040, v0.4.0's pairing set not widened; and the rehearsal record, checked as the v0.4.0 form checks
    its own."""

    def good(self, t):
        """A v0.4.1 rehearsal record that passes: the v0.4.1 bridge in lezConfig, the v0.4.0 post-F-1 guests."""
        import runpy
        core = runpy.run_path(str(t / "vault/script/deploy_core.py"))
        ck = {}
        for line in (t / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv").read_text().splitlines()[1:]:
            c = line.split("\t")
            ck[c[1]] = c[2]
        vault, prover = "0x5A" + "5a" * 19, "0x" + "c3" * 20
        config = {"bedrockGenesisId": "0x" + "11" * 32, "channelId": "0x" + "22" * 32, "bridgeHeader": "0x" + "33" * 32,
                  "bridgeImageId": tsv("v0.4.1")["ferrata_bridge"][0], "evmChainId": 11155111, "vault": vault.lower(),
                  "attestationRootId": "0x" + "44" * 32, "salt": "0x" + "55" * 32}
        rec = t / "vault/results/fork-rehearsal-v041-f1"
        rec.mkdir(parents=True, exist_ok=True)
        files = {
            "params.json": {"checkpointImageIdB": ck["checkpoint_b_lez040"], "checkpointImageIdA": ck["checkpoint_lez040"],
                            "releaseImageId": "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd",
                            "lezConfigId": core["config_id"](config), "lezConfig": config,
                            "genesisState": "0x" + "9a" * 32, "nMin": 4, "tMin": 3},
            "deployment.json": {"chainId": 11155111, "complete": True, "vault": vault},
            "deploy.txt": "fork-dry-x: read back from the chain:\n  vault contract         FerrataVaultV040\n",
            "README.md": "the v0.4.1 rehearsal\n",
            "transcript.txt": (f"13:00:00 FERRATA_OK candidate submitted: submitCandidate(c, prover, seal), prover {prover} (gas 380000)\n"
                               "13:00:01 FERRATA_OK finalizeAttested: final, burn root accepted\n"
                               "13:00:02 FERRATA_OK release 0 paid (wei) 999000000000000\n"
                               f"13:00:03 FERRATA_OK claimOwed by {prover.upper().replace('0X', '0x')} paid (wei) 2000000000000\n"
                               "13:00:03 FERRATA_OK release 0 replayed: refused with NullifierAlreadyUsed\n13:00:04 FORK REHEARSAL 31 OK\n")}
        for name, body in files.items():
            (rec / name).write_text(body if isinstance(body, str) else json.dumps(body))
        return rec, files, config, ck

    def test_this_tree_names_the_missing_record(self):
        _, g = self.gates(ROOT, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL")
        self.assertIn("no v0.4.1 fork rehearsal recorded", g["post-f1-rehearsal"][1])
        self.assertIn("the v0.4.1 bridge build paired with the v0.4.0 post-F-1 checkpoint programs",
                      g["post-f1-rehearsal"][1])

    def test_a_v040_id_where_a_v041_one_belongs(self):
        """deploy_core.py's LEZ041_BRIDGES holding v0.4.0's build, or the v0.4.1 record's bridge row replaced by
        v0.4.0's: each is refused, and so is a widened v0.4.0 pairing set (which would let the v0.4.0 gate take a
        v0.4.1 build for a v0.4.0 zone)."""
        b040, b041 = tsv("v0.4.0")["ferrata_bridge"][0], tsv("v0.4.1")["ferrata_bridge"][0]
        t = self.tree()
        core = t / "vault/script/deploy_core.py"
        text = core.read_text()
        core.write_text(text.replace('LEZ041_BRIDGES = {"' + b041 + '"}', 'LEZ041_BRIDGES = {"' + b040 + '"}'))
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertIn("LEZ041_BRIDGES", g["post-f1-rehearsal"][1])
        self.assertIn("is not v0.4.1's recorded bridge build", g["post-f1-rehearsal"][1])
        core.write_text(text.replace('LEZ040_BRIDGES = {"' + b040 + '"}',
                                     'LEZ040_BRIDGES = {"' + b040 + '", "' + b041 + '"}'))
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertIn("LEZ040_BRIDGES", g["post-f1-rehearsal"][1])
        self.assertIn("is not exactly v0.4.0's recorded bridge build", g["post-f1-rehearsal"][1])
        core.write_text(text)   # the record's row instead: a v0.4.0 id where a v0.4.1 one belongs
        ids = t / "lez/results/v0.4.1/ids-v0.4.1.tsv"
        rows = [r.split("\t") for r in ids.read_text().splitlines()]
        ids.write_text("\n".join("\t".join([r[0], b040, tsv("v0.4.0")["ferrata_bridge"][1]] if r[0] == "ferrata_bridge"
                                        else r) for r in rows) + "\n")
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertIn("is not v0.4.1's recorded bridge build", g["post-f1-rehearsal"][1])

    def test_the_record_itself(self):
        t = self.tree()
        rec, files, config, ck = self.good(t)
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"], ("PASS", g["post-f1-rehearsal"][1]), g["post-f1-rehearsal"])
        self.assertIn("the v0.4.1 bridge build paired with the v0.4.0 post-F-1 checkpoint programs",
                      g["post-f1-rehearsal"][1])

        def write(**changes):
            merged = {**files, **changes}
            for name in files:
                (rec / name).unlink(missing_ok=True)
            for name, body in merged.items():
                if body is not None:
                    (rec / name).write_text(body if isinstance(body, str) else json.dumps(body))
            return self.gates(t, "--only", "post-f1-rehearsal")[1]["post-f1-rehearsal"]

        params = files["params.json"]
        cases = (
            ("v0.4.0's bridge in lezConfig",
             {"params.json": dict(params, lezConfig=dict(config, bridgeImageId=tsv("v0.4.0")["ferrata_bridge"][0]))},
             "is not a recorded LEZ v0.4.1 bridge build"),
            ("rc3's B1 bridge in lezConfig",
             {"params.json": dict(params, lezConfig=dict(config, bridgeImageId="0x847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515"))},
             "is not a recorded LEZ v0.4.1 bridge build"),
            ("a pre-F-1 checkpoint id",
             {"params.json": dict(params, checkpointImageIdB="0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f")},
             "refuses its programs"),
            ("rc3's rule (B) program: v0.4.1 keeps the v0.4.0 checkpoint guests",
             {"params.json": dict(params, checkpointImageIdB="0x8917f58e76aa805dedc04fc5e2b70404f5078b66b271ec44aaa0c78d9f5eaf04",
                                  checkpointImageIdA="0x9140ec7479debc9b40529b0805095d4cfdef93a1e0500c6687a1d7ec4d7c42de")},
             ("not the post-F-1", "would not deploy FerrataVaultV040")),
            ("no three-argument submission",
             {"transcript.txt": files["transcript.txt"].replace("submitCandidate(c, prover, seal)", "submitCandidate(c, seal)")},
             "submitCandidate(c, prover, seal) naming its prover"),
            ("a STOP line", {"transcript.txt": files["transcript.txt"] + "13:00:05 STOP: x\n"}, "has a STOP line"),
            ("the vault read back as the rc3 contract",
             {"deploy.txt": "  vault contract         FerrataVault\n"}, "contract FerrataVaultV040"),
            ("no transcript", {"transcript.txt": None}, "incomplete"),
        )
        for label, change, said in cases:
            with self.subTest(case=label):
                status, detail = write(**change)
                self.assertEqual(status, "FAIL", label)
                for s in (said,) if isinstance(said, str) else said:
                    self.assertIn(s, detail, label)


class RoundtripV041(Temporary):
    """roundtrip-v041: PASS only when e2e/runs/zone-bridge-v041/ exists and scripts/verify.py
    lez041-run-zone-bridge passes on it; today neither does."""

    def test_missing(self):
        _, g = self.gates(ROOT, "--only", "roundtrip-v041")
        self.assertEqual(g["roundtrip-v041"][0], "FAIL")
        self.assertIn("no e2e/runs/zone-bridge-v041/", g["roundtrip-v041"][1])
        self.assertIn("real proofs", g["roundtrip-v041"][1])

    def test_a_directory_alone_is_not_a_record(self):
        t = self.tree()
        (t / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "scripts/verify.py", t / "scripts/verify.py")
        shutil.copytree(ROOT / "scripts/verifylib", t / "scripts/verifylib")
        (t / "e2e/runs/zone-bridge-v041").mkdir(parents=True)
        _, g = self.gates(t, "--only", "roundtrip-v041")
        self.assertEqual(g["roundtrip-v041"][0], "FAIL")
        self.assertIn("scripts/verify.py lez041-run-zone-bridge refuses the record", g["roundtrip-v041"][1])


class GasDrop(Temporary):
    """gas-drop on v0.4.1: the setup refuses the tag today; taught it (v0.4.1 keeps v0.4.0's typed initial key), the
    gate passes."""

    def test_this_tree(self):
        _, g = self.gates(ROOT, "--only", "gas-drop")
        self.assertEqual(g["gas-drop"][0], "FAIL")
        self.assertIn("ferrata-gasdrop-setup does not know LEZ v0.4.1", g["gas-drop"][1])

    def test_taught_v041(self):
        t = self.tree()
        setup = t / "deploy/testnet/host/bin/ferrata-gasdrop-setup"
        text = setup.read_text()
        taught = text.replace("case \"$host\" in v0.4.0-rc3|v0.4.0)", "case \"$host\" in v0.4.0-rc3|v0.4.0|v0.4.1)") \
                     .replace("case \"$tag\" in v0.4.0-rc3|v0.4.0) echo \"$tag\"",
                                          "case \"$tag\" in v0.4.0-rc3|v0.4.0|v0.4.1) echo \"$tag\"") \
                     .replace('if [ "$LEZ_TAG" = v0.4.0 ]; then RLK="$(relayer_v040_key)" || exit 1; fi',
                              'if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then RLK="$(relayer_v040_key)" || exit 1; fi')
        self.assertNotEqual(taught, text)
        setup.write_text(taught)
        _, g = self.gates(t, "--only", "gas-drop")
        self.assertEqual(g["gas-drop"][0], "PASS", g["gas-drop"])
        self.assertIn("records the relayer's typed initial key on v0.4.1 as on v0.4.0", g["gas-drop"][1])


class ZonePins(Temporary):
    """zone-pins: nothing in the site's configuration can hold a v0.4.1 network's zone id or genesis salt today; the
    gate names the gap, and passes once a served config carries a key a bundled client reads."""

    def test_this_tree(self):
        _, g = self.gates(ROOT, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"][0], "FAIL")
        self.assertIn("web-config.py does not know LEZ v0.4.1", g["zone-pins"][1])
        self.assertIn("nothing in the site's configuration can hold", g["zone-pins"][1])
        self.assertIn("getZoneId", g["zone-pins"][1])

    def test_the_two_gaps_apart(self):
        t = self.tree()
        cfg = t / "deploy/testnet/web-config.py"
        text = cfg.read_text()
        taught = text.replace('"v0.4.0-rc3", "v0.4.0"', '"v0.4.0-rc3", "v0.4.0", "v0.4.1"')
        self.assertNotEqual(taught, text)
        cfg.write_text(taught)
        _, g = self.gates(t, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"][0], "FAIL")
        self.assertNotIn("does not know LEZ v0.4.1", g["zone-pins"][1])
        self.assertIn("nothing in the site's configuration can hold", g["zone-pins"][1])

    def test_a_config_key_a_client_reads(self):
        t = self.tree()
        for rel in ("wallet/config.json", "wallet/app.js"):
            (t / "deploy/testnet/web" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "deploy/testnet/web" / rel, t / "deploy/testnet/web" / rel)
        cfg = t / "deploy/testnet/web/wallet/config.json"
        doc = json.loads(cfg.read_text())
        doc["zoneId"] = "0x" + "12" * 32   # the chain's zone, pinned where the site is configured
        cfg.write_text(json.dumps(doc, indent=2))
        app = t / "deploy/testnet/web/wallet/app.js"
        app.write_text(app.read_text() + "\nif (cfg.zoneId) console.log(cfg.zoneId);\n")
        _, g = self.gates(t, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"][0], "FAIL", g["zone-pins"])   # web-config.py still refuses the tag
        cfg2 = t / "deploy/testnet/web-config.py"
        text = cfg2.read_text()
        cfg2.write_text(text.replace('"v0.4.0-rc3", "v0.4.0"', '"v0.4.0-rc3", "v0.4.0", "v0.4.1"'))
        _, g = self.gates(t, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"], ("PASS", g["zone-pins"][1]), g["zone-pins"])
        self.assertIn("wallet/config.json's 'zoneId' (read by wallet/app.js)", g["zone-pins"][1])


class PrivateAttest(Temporary):
    """private-attest on v0.4.1: no v0.4.1 attest record exists yet; the gate names it."""

    def test_missing(self):
        _, g = self.gates(ROOT, "--only", "private-attest")
        self.assertEqual(g["private-attest"][0], "FAIL")
        self.assertIn("no e2e/runs/ci-sequencer-attest-v041/", g["private-attest"][1])


class Programs(Temporary):
    """programs on v0.4.1: --programs DIR is held to v0.4.1's records (a stand-in, or v0.4.0's build, is refused)."""

    def stand_ins(self):
        import hashlib
        d = self.d / "programs"
        d.mkdir()
        for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names",
                  "ferrata_msg", "ferrata_msg_v2"):
            (d / f"{n}.bin").write_bytes(b"\x7fELF stand-in " + n.encode())
        sums = {f"{n}.bin": hashlib.sha256((d / f"{n}.bin").read_bytes()).hexdigest()
                for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names",
                          "ferrata_msg", "ferrata_msg_v2")}
        (d / "SHA256SUMS").write_text("".join(f"{s}  {n}\n" for n, s in sorted(sums.items())))
        return d, sums

    def test_stand_ins_refused_against_the_v041_records(self):
        d, _ = self.stand_ins()
        _, g = self.gates(ROOT, "--only", "programs", "--programs", str(d))
        self.assertEqual(g["programs"][0], "FAIL")
        self.assertIn("ferrata_bridge.bin: sha256 is not the v0.4.1 record's", g["programs"][1])
        # v0.4.0's build staged where v0.4.1's belongs: refused with v0.4.1's record named
        (d / "ferrata_bridge.bin").write_bytes(b"\x7fELF v0.4.0's bridge build")
        (d / "SHA256SUMS").write_text("")
        _, g = self.gates(ROOT, "--only", "programs", "--programs", str(d))
        self.assertIn("ferrata_bridge.bin: sha256 is not the v0.4.1 record's", g["programs"][1])
        self.assertIn("image 0xb6cafbf7", g["programs"][1])





if __name__ == "__main__":
    unittest.main(verbosity=1)
