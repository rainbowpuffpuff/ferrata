#!/usr/bin/env python3
"""Tests of the zone scripts' tag logic, without a node or a sequencer (python3 -I checkpoint/attestor/test_zone_scripts.py).

Each script is run against fake LEZ trees and bundles made under this tree's ignored .scratch/ (never /tmp), and must
refuse what does not belong together before it starts or writes anything: zone.sh (a v0.4.0 tree with an rc3 bundle or
one of no tag; an rc3 bundle with rc1's devnet configuration still accepted, as the F.7 runs used; the same for v0.4.1),
zone-bridge.sh (no defaults on v0.4.0 and v0.4.1: ZB_BUNDLE, ZB_PROGRAMS, ZB_CHECKPOINT_A, ZB_CHECKPOINT_B; nothing
written under e2e/runs/), zone-attest.sh and zone-v040.sh (a tree of no known tag, or neither v0.4.0 nor v0.4.1).
What no run can check here (it needs a built LEZ) is checked textually instead: a v0.4.1 run's records name the salt
the channel's creator drew and the zone id its sequencer reports, under the v0.4.1 guard only.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKPOINT = os.path.dirname(HERE)
REPO = os.path.dirname(CHECKPOINT)
SCRATCH = os.path.join(REPO, ".scratch")


def have(tool):
    return shutil.which(tool) is not None


class Scripts(unittest.TestCase):
    def setUp(self):
        os.makedirs(SCRATCH, exist_ok=True)
        self.d = tempfile.mkdtemp(prefix="test-zone-scripts-", dir=SCRATCH)
        self.tmpdir = os.path.join(self.d, "tmpdir")
        os.makedirs(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def tree(self, tag):
        t = os.path.join(self.d, "upstream", f"lez-{tag}")
        os.makedirs(os.path.join(t, "lez", "configs", "docker-all-in-one", "devnet"), exist_ok=True)
        os.makedirs(os.path.join(t, "bedrock"), exist_ok=True)
        return t

    def bundle(self, tag_line):
        b = os.path.join(self.d, "bundle-src")
        shutil.rmtree(b, ignore_errors=True)
        os.makedirs(os.path.join(b, "lez-config"))
        os.makedirs(os.path.join(b, "bin"))
        os.makedirs(os.path.join(b, "node"))
        if tag_line is not None:
            with open(os.path.join(b, "lez-config", "lez-tag.txt"), "w") as f:
                f.write(tag_line + "\n")
        with open(os.path.join(b, "node", "logos-blockchain-node"), "w") as f:
            f.write("#!/bin/sh\nexit 3\n")
        with open(os.path.join(b, "bin", "sequencer_service"), "w") as f:
            f.write("#!/bin/sh\nexit 3\n")
        subprocess.run(["bash", "-c", 'cd "$1" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS', "x", b], check=True)
        out = os.path.join(self.d, "bundle.tar.zst")
        subprocess.run(["bash", "-c", 'tar -C "$1" -cf - . | zstd -q -f -o "$2"', "x", b, out], check=True)
        return out

    def run_script(self, args, env, cwd=CHECKPOINT):
        e = dict(os.environ, TMPDIR=self.tmpdir, **env)
        return subprocess.run(["bash", *args], cwd=cwd, env=e, capture_output=True, text=True, timeout=120)

    # ---- zone.sh ---------------------------------------------------------------------------------------------------
    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_v040_tree_needs_v040_bundle(self):
        t = self.tree("v0.4.0")
        for line in ("v0.4.0-rc3 bafd07be0701398f9bc435f73ab05e9a7936c301", None):
            p = self.run_script(["attestor/zone.sh", self.bundle(line), os.path.join(self.d, "out"), "1"], {"ZONE_LEZ": t})
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("zone.sh: the bundle is LEZ", p.stdout + p.stderr)

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_v040_bundle_needs_v040_tree(self):
        t = self.tree("v0.4.0-rc3")
        p = self.run_script(["attestor/zone.sh", self.bundle("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115"),
                             os.path.join(self.d, "out"), "1"], {"ZONE_LEZ": t})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("the bundle is LEZ v0.4.0, the tree v0.4.0-rc3", p.stdout + p.stderr)

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_rc1_tree_with_rc3_bundle_passes_the_tag_check(self):
        # the F.7 runs: rc1's devnet configuration (the same as rc3's) with an rc3 bundle. The tag check passes; the run
        # then stops later, at the missing Bedrock configuration of the fake tree (not with exit 2 from the tag check).
        t = self.tree("v0.4.0-rc1")
        p = self.run_script(["attestor/zone.sh", self.bundle("v0.4.0-rc3 bafd07be0701398f9bc435f73ab05e9a7936c301"),
                             os.path.join(self.d, "out"), "1"], {"ZONE_LEZ": t})
        self.assertNotIn("the bundle is LEZ", p.stdout + p.stderr)
        self.assertIn("node-config.yaml", p.stdout + p.stderr)

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_v041_tree_needs_v041_bundle(self):
        t = self.tree("v0.4.1")
        for line in ("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115",
                     "v0.4.0-rc3 bafd07be0701398f9bc435f73ab05e9a7936c301", None):
            p = self.run_script(["attestor/zone.sh", self.bundle(line), os.path.join(self.d, "out"), "1"], {"ZONE_LEZ": t})
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("zone.sh: the bundle is LEZ", p.stdout + p.stderr)
            self.assertIn("the tree v0.4.1", p.stdout + p.stderr)

    def test_zone_unknown_tag(self):
        t = self.tree("v0.5.0")
        p = self.run_script(["attestor/zone.sh", os.path.join(self.d, "nothing.tar.zst"), os.path.join(self.d, "out")], {"ZONE_LEZ": t})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("not a LEZ tree of a known tag", p.stdout + p.stderr)

    def test_zone_v041_tree_needs_the_v041_bundle(self):
        # a v0.4.1 tree runs the same steps, but its bundle must be the tree's own tag: a v0.4.0 bundle on a v0.4.1
        # tree (or the other way round) is refused before anything is written, not by `setup` failing on the salt
        t = self.tree("v0.4.1")
        for line in ("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115", "v0.4.0-rc3 bafd07be0701398f9bc435f73ab05e9a7936c301"):
            p = self.run_script(["attestor/zone-v040.sh", "standalone", self.bundle(line), os.path.join(self.d, "out")],
                                {"ZONE_LEZ": t})
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("the bundle is not LEZ v0.4.1", p.stdout + p.stderr)
        t0 = self.tree("v0.4.0")
        p = self.run_script(["attestor/zone-v040.sh", "standalone", self.bundle("v0.4.1 347821138182b9daf09b5a8472ef003d959f51b2"),
                             os.path.join(self.d, "out")], {"ZONE_LEZ": t0})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("the bundle is not LEZ v0.4.0", p.stdout + p.stderr)

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_v041_tree_with_its_bundle_passes_the_tag_check(self):
        # the gate passed: the run stops later, at the fake bundle's missing local.json (not with exit 2 of the tag check)
        t = self.tree("v0.4.1")
        p = self.run_script(["attestor/zone-v040.sh", "standalone", self.bundle("v0.4.1 347821138182b9daf09b5a8472ef003d959f51b2"),
                             os.path.join(self.d, "out")], {"ZONE_LEZ": t})
        self.assertNotEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertNotIn("is not LEZ", p.stdout + p.stderr)

    def test_peer_topology_of_the_generated_configurations(self):
        # zone.sh's four sequencers each list the three others (npeers 4); zone-bridge.sh's leave room for the fifth key
        # its rotation stakes (npeers 5); zl_seq_cfg's own test shows what npeers does to the peer list
        import re
        def calls(path):
            with open(path) as f:
                return re.findall(r'zl_seq_cfg "\$(?:dev|DEV)/sequencer_config\.json" (\S+) "\$(?:work|W)/cfg-\$(?:i|1)\.json" "\$(?:api|API)" "\$(?:i|1)" (\d+) "\$TAG"', f.read())
        self.assertEqual(calls(os.path.join(HERE, "zone.sh")), [("-", "4")])
        self.assertEqual(calls(os.path.join(HERE, "zone-bridge.sh")), [('"$LEZ/lez/sequencer/service/networks/local.json"', "5")])

    # ---- zone-bridge.sh --------------------------------------------------------------------------------------------
    def test_zone_bridge_v040_has_no_defaults(self):
        for tag in ("v0.4.0", "v0.4.1"):
            with self.subTest(tag=tag):
                t = self.tree(tag)
                name = "test-zone-scripts-never-" + os.path.basename(self.d)
                run = os.path.join("e2e", "runs", name)
                full = {"ZB_BUNDLE": "b.tar.zst", "ZB_PROGRAMS": "p", "ZB_CHECKPOINT_A": "a", "ZB_CHECKPOINT_B": "b"}
                try:
                    for missing in full:
                        env = {k: v for k, v in full.items() if k != missing}
                        env["ZB_LEZ"] = t
                        for k in full:  # an inherited value would hide the missing one
                            os.environ.pop(k, None)
                        for stage in ("build", "zone", "input", "prove", "releases", "vault", "fixture", "verify", "gpu-jobs",
                                      "gpu-seals", "groth16"):
                            p = self.run_script(["checkpoint/attestor/zone-bridge.sh", stage, run], env, cwd=REPO)
                            self.assertEqual(p.returncode, 2, (tag, missing, stage, p.stdout + p.stderr))
                            self.assertIn(f"no default {missing}", p.stdout + p.stderr)
                            self.assertFalse(os.path.exists(os.path.join(REPO, run)), "the refused stage wrote its run directory")
                finally:
                    shutil.rmtree(os.path.join(REPO, run), ignore_errors=True)

    def test_zone_bridge_unknown_tag(self):
        t = self.tree("v0.5.0")
        run = os.path.join("e2e", "runs", "test-zone-scripts-never-" + os.path.basename(self.d))
        try:
            p = self.run_script(["checkpoint/attestor/zone-bridge.sh", "zone", run], {"ZB_LEZ": t}, cwd=REPO)
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("not a LEZ tree of a known tag", p.stdout + p.stderr)
            self.assertFalse(os.path.exists(os.path.join(REPO, run)))
        finally:
            shutil.rmtree(os.path.join(REPO, run), ignore_errors=True)

    def test_zone_bridge_checks_the_checkpoint_builds_layout(self):
        # an attestor, realblocks-crown or attestor-refusals of the other LEZ layout signs or builds nothing on this
        # zone's blocks: every stage that runs one stops first (round 1's v0.4.0 run stopped at the final rounds instead)
        import re
        text = open(os.path.join(HERE, "zone-bridge.sh")).read()
        m = re.search(r"^check_layouts\(\) \{.*?^\}\n", text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        self.assertIn('CK_TARGET="$REPO/checkpoint/target/lez040"; CK_FEATURES=(--features lez-0-4-0)', text)
        for stage in ("stage_build", "stage_zone", "stage_input", "stage_verify"):
            body = re.search(r"^" + stage + r"\(\) \{.*?^\}\n", text, re.MULTILINE | re.DOTALL).group(0)
            self.assertIn("check_layouts", body, stage)
            if stage != "stage_build":   # the build checks what it built; the others check before they write anything
                lines = [l.strip() for l in body.splitlines()[1:]]
                first_write = next(i for i, l in enumerate(lines) if re.search(r"\b(mkdir|rm -rf|cp|tee|>)", l)
                                   and not l.startswith("[ -e"))
                self.assertLess(lines.index("check_layouts"), first_write, stage)

        def fake(name, out, rc=0):
            os.makedirs(os.path.join(self.d, "a dir"), exist_ok=True)   # a path with a space is one path
            path = os.path.join(self.d, "a dir", name)
            with open(path, "w") as f:
                f.write(f"#!/bin/sh\necho {out}\nexit {rc}\n")
            os.chmod(path, 0o755)
            return path

        def run(att, rc_, ref, layout):
            env = dict(os.environ, ATT=att, RC=rc_, REF=ref, LAYOUT=layout, TAG="v0.4.0")
            return subprocess.run(["bash", "-c", m.group(0) + "check_layouts"], env=env, capture_output=True, text=True,
                                  timeout=20)

        v040, rc1, old = fake("v040", "v0.4.0"), fake("rc1", "v0.4.0-rc1"), fake("old", "unknown command layout", 1)
        self.assertEqual(run(v040, v040, v040, "v0.4.0").returncode, 0)
        self.assertEqual(run(rc1, rc1, rc1, "v0.4.0-rc1").returncode, 0)
        for att, rc_, ref, said in ((rc1, v040, v040, "'v0.4.0-rc1', not v0.4.0"), (v040, rc1, v040, "'v0.4.0-rc1'"),
                                    (v040, v040, rc1, "'v0.4.0-rc1'"), (old, v040, v040, "'none', not v0.4.0")):
            p = run(att, rc_, ref, "v0.4.0")
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn(said, p.stdout)

    # ---- zone-bundle.sh add-programs ---------------------------------------------------------------------------------
    def programs(self, good=True, drop=None, prefix="", extra=()):
        d = os.path.join(self.d, "programs")
        os.makedirs(d, exist_ok=True)
        import hashlib, json
        lines = []
        for name, body in (("ferrata_lez", b"lez-elf"), ("ferrata_bridge", b"bridge-elf")):
            with open(os.path.join(d, name + ".bin"), "wb") as f:
                f.write(body)
            sha = hashlib.sha256(body if good or name == "ferrata_lez" else b"other").hexdigest()
            if name != drop:
                lines.append(json.dumps({"program": prefix + name + ".bin", "image_id": "0x" + "00" * 32, "sha256": sha}))
        lines += [json.dumps(e) for e in extra]
        with open(os.path.join(d, "ids.jsonl"), "w") as f:
            f.write("\n".join(lines) + "\n")
        fx = os.path.join(self.d, "fixture")
        os.makedirs(fx, exist_ok=True)
        for n in ("bootstrap.ssz", "update_1409.ssz", "beacon_header_11550000_second.json", "SOURCE.md", "unrelated.txt"):
            with open(os.path.join(fx, n), "w") as f:
                f.write(n)
        return d, fx

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_add_programs(self):
        src = self.bundle("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115")
        progs, fx = self.programs()
        new = os.path.join(self.d, "new.tar.zst")
        p = self.run_script(["checkpoint/attestor/zone-bundle.sh", "add-programs", src, progs, fx, new], {}, cwd=REPO)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        x = os.path.join(self.d, "x")
        os.makedirs(x)
        subprocess.run(["bash", "-c", 'zstd -q -d -c "$1" | tar -C "$2" -xf - && cd "$2" && sha256sum -c --quiet SHA256SUMS', "x", new, x], check=True)
        self.assertEqual(sorted(os.listdir(os.path.join(x, "program"))), ["ferrata_bridge.bin", "ferrata_lez.bin"])
        self.assertEqual(sorted(os.listdir(os.path.join(x, "fixture"))),
                         ["SOURCE.md", "beacon_header_11550000_second.json", "bootstrap.ssz", "update_1409.ssz"])
        with open(os.path.join(x, "lez-config", "lez-tag.txt")) as f:
            self.assertTrue(f.read().startswith("v0.4.0 "))          # the rest of the bundle kept
        self.assertFalse(any(n.startswith(".add-programs") for n in os.listdir(self.d)))

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_add_programs_refuses_a_program_ids_do_not_name(self):
        src = self.bundle("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115")
        progs, fx = self.programs(good=False)
        new = os.path.join(self.d, "new.tar.zst")
        p = self.run_script(["checkpoint/attestor/zone-bundle.sh", "add-programs", src, progs, fx, new], {}, cwd=REPO)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("ferrata_bridge.bin is not the sha256 ids.jsonl names", p.stderr)
        self.assertFalse(os.path.exists(new))

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_add_programs_needs_an_entry_per_program(self):
        src = self.bundle("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115")
        progs, fx = self.programs(drop="ferrata_bridge")
        new = os.path.join(self.d, "new.tar.zst")
        p = self.run_script(["checkpoint/attestor/zone-bundle.sh", "add-programs", src, progs, fx, new], {}, cwd=REPO)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("ids.jsonl names no single sha256 for ferrata_bridge.bin", p.stderr)
        self.assertFalse(os.path.exists(new))

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_add_programs_refuses_conflicting_entries(self):
        # a second entry for the same program with another sha256: which build is meant is unknown, so neither is taken
        src = self.bundle("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115")
        progs, fx = self.programs(extra=[{"program": "other/ferrata_bridge.bin", "image_id": "0x" + "11" * 32,
                                          "sha256": "ab" * 32}])
        new = os.path.join(self.d, "new.tar.zst")
        p = self.run_script(["checkpoint/attestor/zone-bundle.sh", "add-programs", src, progs, fx, new], {}, cwd=REPO)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("ids.jsonl names no single sha256 for ferrata_bridge.bin", p.stderr)
        self.assertFalse(os.path.exists(new))

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_add_programs_takes_path_shaped_entries(self):
        src = self.bundle("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115")
        progs, fx = self.programs(prefix="build/programs/")
        new = os.path.join(self.d, "new.tar.zst")
        p = self.run_script(["checkpoint/attestor/zone-bundle.sh", "add-programs", src, progs, fx, new], {}, cwd=REPO)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    # ---- zone-attest.sh, zone-v040.sh ------------------------------------------------------------------------------
    def test_zone_attest_unknown_tag(self):
        t = self.tree("v9")
        z = os.path.join(self.d, "zone")
        os.makedirs(z)
        p = self.run_script(["attestor/zone-attest.sh", z, os.path.join(self.d, "out")], {"ZONE_LEZ": t})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("not a LEZ tree of a known tag", p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmpdir, "attestor-zone-attest")))

    def test_zone_v040_refuses_other_tags(self):
        for tag in ("v0.4.0-rc3", "v0.4.0-rc1", "v0.4.2"):
            t = self.tree(tag)
            p = self.run_script(["attestor/zone-v040.sh", "standalone", os.path.join(self.d, "b.tar.zst"), os.path.join(self.d, "out")],
                                {"ZONE_LEZ": t})
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("is not LEZ v0.4.0", p.stdout + p.stderr)

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_v040_refuses_an_rc3_bundle(self):
        t = self.tree("v0.4.0")
        p = self.run_script(["attestor/zone-v040.sh", "vote", self.bundle("v0.4.0-rc3 bafd07be0701398f9bc435f73ab05e9a7936c301"),
                             os.path.join(self.d, "out")], {"ZONE_LEZ": t})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("the bundle is not LEZ v0.4.0", p.stdout + p.stderr)

    @unittest.skipUnless(have("zstd"), "zstd is not installed")
    def test_zone_v041_refuses_a_v040_bundle(self):
        t = self.tree("v0.4.1")
        for line in ("v0.4.0 a255b42c0fc80d1cb219454a3a1f5ec3b5d92115",
                     "v0.4.0-rc3 bafd07be0701398f9bc435f73ab05e9a7936c301", None):
            p = self.run_script(["attestor/zone-v040.sh", "vote", self.bundle(line), os.path.join(self.d, "out")],
                                {"ZONE_LEZ": t})
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("the bundle is not LEZ v0.4.1", p.stdout + p.stderr)

    # ---- the v0.4.1 records: the chain's own salt and zone id, guarded by the tag ------------------------------------
    def test_v041_records_name_the_chains_own_salt_and_zone(self):
        # The salt a run records must be the one the channel's creator drew (`setup --create-channel` writes it into
        # its home's config, setup.rs), read back from that home — not the template's, which every chain shares — and
        # the zone id is the sequencer's own getZoneId answer. Both only on v0.4.1: a v0.4.0 run must reach none of
        # it (its homes have no salt, so the guard is zl_is_v041, not the v0.4.0-generation predicates). Textual:
        # these blocks need a built LEZ to run, which these tests do not have.
        # script: (the homes a salt read may name, salt reads, zone-id facts)
        wanted = {"zone.sh": (("$work/seq-0",), 1, 0), "zone-bridge.sh": (("$W/seq-0",), 1, 0),
                  "zone-v040.sh": (("$H", "$work/seq-0"), 2, 2)}
        for name, (homes, salts, zones) in wanted.items():
            with open(os.path.join(HERE, name)) as f:
                lines = f.read().splitlines()
            for i, line in enumerate(lines):
                if "zl_home_genesis_salt" not in line or 'salt="' not in line:
                    continue
                with self.subTest(script=name, line=i + 1, text=line.strip()):
                    self.assertTrue(any(f'zl_home_genesis_salt "{h}"' in line for h in homes),
                                    "the salt is read from another home than the channel's creator's")
                    guard = [l for l in lines[max(0, i - 8):i] if "zl_is_v041" in l]   # a v0.4.0 run must not reach it
                    self.assertTrue(guard, "the salt read is not guarded by zl_is_v041")
                    self.assertNotRegex("".join(guard), r"zl_is_v040(plus)?\b")
            self.assertEqual(sum("zl_home_genesis_salt" in l and 'salt="' in l for l in lines), salts, name)
            self.assertEqual(sum("fact_s zone_id" in l for l in lines), zones, name)
        with open(os.path.join(HERE, "zone-v040.sh")) as f:
            lines = f.read().splitlines()
        for i, line in enumerate(lines):
            if "fact_s zone_id" not in line:
                continue
            with self.subTest(zone_id_line=i + 1):
                self.assertRegex(lines[i - 1], r'zl_zone_id "\$\(?(seq_url 0|R)\)?"\)')
                self.assertTrue([l for l in lines[max(0, i - 8):i] if "zl_is_v041" in l],
                                "the zone-id read is not guarded by zl_is_v041")

    def test_zone_v040_deploy_program_checks_the_loader_caps_on_v041(self):
        """zone-v040.sh's ZONE_PROGRAM deploy (the one deploy path of the zone scripts, which run on v0.4.1 too) refuses
        a program over LEZ v0.4.1's loader caps before any account is made for it (LEZ #1165: at most 8 PT_LOAD segments
        and 4 MiB of summed p_memsz in the user ELF), with lez/scripts/load-limits.py as the guard (its own tests cover
        the measuring; deploy/testnet/tests/test_load_limits_guard.py the deploy scripts' guards)."""
        text = (open(os.path.join(CHECKPOINT, "attestor", "zone-v040.sh"), encoding="utf-8")).read()
        body = text[text.index("deploy_program() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('if zl_is_v041 "$TAG"; then', body, "deploy_program has no v0.4.1 guard")
        guard = body.index('if zl_is_v041 "$TAG"; then')
        self.assertIn('lez/scripts/load-limits.py" "$elf"', body[guard:guard + 200])
        # Textual (deploy_program needs a running zone): the guard comes before the first account the deploy makes.
        self.assertLess(guard, body.index("w account new public"))

    # ---- zone-v040.sh's EXIT trap: the records scrubbed, and a scrub that refuses fails the run ---------------------
    def cleanup_rc(self, run_rc, scrub_rc, last_log_line=None):
        """zone-v040.sh's cleanup() alone (taken from the script), after a run that exits RUN_RC, with a stand-in
        scripts/scrub_records.py that exits SCRUB_RC; (the trap's exit status, the records it left)."""
        fake = os.path.join(self.d, "repo")
        os.makedirs(os.path.join(fake, "scripts"), exist_ok=True)
        with open(os.path.join(fake, "scripts", "scrub_records.py"), "w") as f:
            f.write(f"import sys\nprint('stand-in scrub')\nsys.exit({scrub_rc})\n")
        work, recs = os.path.join(self.d, "work"), os.path.join(self.d, "recs")
        os.makedirs(os.path.join(work, "logs"), exist_ok=True)
        with open(os.path.join(work, "logs", "seq.log"), "w") as f:
            f.write("".join(f"line {i}\n" for i in range(500)))
        if last_log_line is not None:
            os.makedirs(recs, exist_ok=True)
            with open(os.path.join(recs, "run.log"), "w") as f:
                f.write(last_log_line + "\n")
        facts = os.path.join(work, "facts.jsonl")
        with open(facts, "w") as f:
            f.write('{"a": 1}\n{"b": "2"}\n')
        script = os.path.join(HERE, "zone-v040.sh")
        body = (f'sleep() {{ :; }}; PIDS=(); REPO="$1"; RECS="$2"; work="$3"; FACTS="$4"; SPIKE="$5"\n'
                f'eval "$(sed -n "/^cleanup() {{/,/^}}$/p" "$6")"\n'
                f'trap cleanup EXIT\n(exit {run_rc})\n')
        p = subprocess.run(["bash", "-c", "set -uo pipefail\n" + body, "x", fake, recs, work, facts, self.d, script],
                           capture_output=True, text=True, timeout=60)
        return p, recs

    def test_cleanup_keeps_a_passing_run_when_the_scrub_passes(self):
        p, recs = self.cleanup_rc(0, 0)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        import json
        with open(os.path.join(recs, "facts.json")) as f:
            self.assertEqual(json.load(f), {"a": 1, "b": "2"})
        with open(os.path.join(recs, "logs", "seq.log")) as f:
            lines = f.read().splitlines()
        self.assertEqual((len(lines), lines[0], lines[-1]), (400, "line 100", "line 499"))   # the last 400 lines
        with open(os.path.join(recs, "scrub.txt")) as f:
            self.assertIn("stand-in scrub", f.read())

    def test_cleanup_fails_a_passing_run_whose_scrub_refuses(self):
        p, _ = self.cleanup_rc(0, 1)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the records name this machine", p.stderr)

    def test_cleanup_keeps_a_failed_run_s_status(self):
        for scrub in (0, 1):
            p, _ = self.cleanup_rc(3, scrub)
            self.assertEqual(p.returncode, 3, (scrub, p.stdout + p.stderr))

    def test_cleanup_says_why_a_silent_failure_stopped(self):
        # a command that failed under set -e left no STOP line: the trap writes one; a run that said why gets no second
        recs = os.path.join(self.d, "recs")
        shutil.rmtree(recs, ignore_errors=True)
        self.cleanup_rc(3, 0)
        with open(os.path.join(recs, "run.log")) as f:
            self.assertIn("STOP: exit 3 without a STOP line", f.read())
        shutil.rmtree(recs)
        self.cleanup_rc(1, 0, last_log_line="[01:02:03] STOP: unstake: refused")
        with open(os.path.join(recs, "run.log")) as f:
            self.assertEqual(f.read().splitlines(), ["[01:02:03] STOP: unstake: refused"])
        shutil.rmtree(recs)
        self.cleanup_rc(0, 0)
        self.assertFalse(os.path.exists(os.path.join(recs, "run.log")))


if __name__ == "__main__":
    unittest.main(verbosity=1)
