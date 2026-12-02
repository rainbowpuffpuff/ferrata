#!/usr/bin/env python3
"""The pins V041-REDEPLOY.md names, held to this tree's records.

    python3 -I deploy/testnet/tests/test_v041_pins.py

Every id, commit, version and sha256 the rc3 -> v0.4.1 redeploy runbook names is checked against the record it comes
from — the v0.4.1 ids table (lez/results/v0.4.1/ids-v0.4.1.tsv), the checkpoint ids table
(docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv), docs/image-ids.md, lez/scripts/lez-select.sh's and
deploy/testnet/lez-tag.sh's v0.4.1 commit and versions, zone-lib.sh's v0.4.1 facts, vault/script/deploy_core.py's
pairing sets, the gateway's v0.4.1 method set, lez/scripts/load-limits.py's caps and (when the upstream tree is
present beside this one) LEZ v0.4.1's own built-in program artifacts — and each test fails when the runbook's value
is changed. Nothing is built; nothing runs but this tree's own files (zone-lib.sh's functions among them, which
define nothing and touch nothing).
"""
import hashlib
import os
import pathlib
import re
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / ".scratch"
SCRATCH.mkdir(exist_ok=True)
RUNBOOK = TESTNET / "V041-REDEPLOY.md"
V041_IDS = ROOT / "lez/results/v0.4.1/ids-v0.4.1.tsv"
CHECKPOINT_IDS = ROOT / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv"
LEZ_V041 = ROOT.parent / "upstream" / "lez-v0.4.1"
TEXT = RUNBOOK.read_text()


def need_lez_v041(test):
    """Skip the rest of a test that reads LEZ v0.4.1's own source when it is not beside this tree (CI's links job
    does not fetch it; scripts/fetch-upstream.sh does). The test's checks before this call still ran."""
    if not (LEZ_V041 / "Cargo.toml").exists():
        test.skipTest(f"{LEZ_V041} is not present beside this tree (scripts/fetch-upstream.sh fetches it)")

# The site programs the redeploy deploys (V041-REDEPLOY.md §1's table and §3.6's command), by the ids table's guest
# name; the record's other eight guests are test and variant builds the site does not deploy.
SITE_PROGRAMS = ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names",
                 "ferrata_msg", "ferrata_msg_v2")
RC3_COMMIT = "bafd07be0701398f9bc435f73ab05e9a7936c301"
V041_COMMIT = "347821138182b9daf09b5a8472ef003d959f51b2"
RELEASE_31 = "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd"


def tsv(path, key, columns):
    """A record table's rows as {key: {column: value}} (its header names the columns)."""
    lines = path.read_text().splitlines()
    head = lines[0].split("\t")
    at = [head.index(c) for c in (key, *columns)]
    return {row.split("\t")[at[0]]: dict(zip(columns, [row.split("\t")[i] for i in at[1:]]))
            for row in lines[1:] if row.strip()}


def v041_records():
    return tsv(V041_IDS, "guest", ("image_id", "binary_sha256", "binary_bytes"))


def checkpoint_records():
    return tsv(CHECKPOINT_IDS, "name", ("image_id", "sha256_bin", "bytes_bin"))


def zone_lib(*functions):
    """zone-lib.sh's functions, sourced and called: their answers for a tag (functions only, no side effects)."""
    r = subprocess.run(["bash", "-c", ". " + str(ROOT / "checkpoint/attestor/zone-lib.sh") + "; " + "; ".join(functions)],
                       capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return r.stdout.splitlines()


class Tag(unittest.TestCase):
    """The tag's commit and versions, as the runbook names them and the tree's tag tables pin them."""

    def selector_commit(self, tag):
        text = (ROOT / "lez/scripts/lez-select.sh").read_text()
        return re.search(rf"{re.escape(tag)}\) echo ([0-9a-f]{{40}}) ;;", text).group(1)

    def test_the_release_commits(self):
        # rc3's (what the network runs today) and v0.4.1's, one pin in each tree table that names them
        for commit, tag in ((V041_COMMIT, "v0.4.1"), (RC3_COMMIT, "v0.4.0-rc3")):
            with self.subTest(tag=tag):
                self.assertEqual(self.selector_commit(tag), commit)
                self.assertIn(commit, TEXT)
        for path in ("deploy/testnet/lez-tag.sh", "checkpoint/attestor/zone-lib.sh"):
            self.assertIn(V041_COMMIT, (ROOT / path).read_text(), f"{path} does not pin v0.4.1's commit")
        self.assertIn(V041_COMMIT, (ROOT / "deploy/testnet/lez-tag.sh").read_text())

    def test_the_feature_and_the_wallet_import(self):
        self.assertIn('v0.4.1) echo \'"lez-041"\'', (ROOT / "lez/scripts/lez-select.sh").read_text())
        self.assertIn("lez-041", TEXT)
        case = re.search(r"v0\.4\.1\)\n(.*?);;", (ROOT / "deploy/testnet/lez-tag.sh").read_text(), re.S).group(1)
        self.assertIn("WALLET_IMPORT_FLAG=--secret", case)
        self.assertIn("--secret", TEXT)

    def test_r0vm_and_bedrock(self):
        # r0vm 3.1.0 (v0.4.0's, kept) and the node release 0.4.0 (not v0.4.0 redeploy's 0.4.0-rc.2)
        release, r0vm = zone_lib("zl_bedrock_release v0.4.1", "zl_r0vm_version v0.4.1")
        self.assertEqual((release, r0vm), ("0.4.0", "3.1.0"))
        self.assertIn("r0vm **3.1.0**", TEXT)
        self.assertIn("Bedrock **0.4.0**", TEXT)
        case = re.search(r"v0\.4\.1\)\n(.*?);;", (ROOT / "deploy/testnet/lez-tag.sh").read_text(), re.S).group(1)
        self.assertIn("BEDROCK_RELEASE=0.4.0", case)
        self.assertIn("R0VM_VERSION=3.1.0", case)
        # zone-sdk v0.2.1 (the sdk pin of v0.4.1's tree, which the runbook names beside the node release)
        self.assertIn("zone-sdk", TEXT)
        self.assertIn("v0.2.1", TEXT)
        need_lez_v041(self)
        lock = (LEZ_V041 / "Cargo.toml").read_text()
        self.assertIn('logos-blockchain-zone-sdk = { git = "https://github.com/logos-blockchain/logos-zone-sdk.git", tag = "v0.2.1"', lock)
        self.assertIn('tag=0.4.0#445493b010c45601f4f38fb99e4b124f0668aa1c', (LEZ_V041 / "Cargo.lock").read_text())


class ProgramIds(unittest.TestCase):
    """Every program id the runbook names is the v0.4.1 ids table's (and the checkpoint table's, kept from v0.4.0)."""

    def test_the_site_programs(self):
        rec = v041_records()
        for guest in SITE_PROGRAMS:
            with self.subTest(guest=guest):
                self.assertIn(guest, rec, f"{V041_IDS} has no row for {guest}")
                self.assertIn(rec[guest]["image_id"], TEXT,
                              f"the runbook does not name {guest}'s v0.4.1 image id")

    def test_not_the_older_builds(self):
        # the older builds' ids appear only where the runbook says what the plan must not show (§3.6), once each
        v040 = tsv(ROOT / "lez/results/v0.4.0/ids-v0.4.0.tsv", "guest", ("image_id",))
        for label, prefix in (("v0.4.0's attestation program", v040["ferrata_lez"]["image_id"][:10]),
                              ("v0.4.0's bridge program", v040["ferrata_bridge"]["image_id"][:10]),
                              ("rc3's attestation program", "0x816d1fef"),
                              ("rc3's B1 bridge", "0x847a4336")):
            with self.subTest(build=label):
                lines = [line for line in TEXT.splitlines() if prefix in line]
                self.assertEqual(len(lines), 1, f"{label} named {len(lines)} times, once expected")
                self.assertIn("not ", lines[0])
        self.assertIn("not rc3’s", TEXT)

    def test_the_checkpoint_programs_are_kept(self):
        rec = checkpoint_records()
        for name in ("checkpoint_b_lez040", "checkpoint_lez040", "segment_lez040"):
            with self.subTest(name=name):
                self.assertIn(rec[name]["image_id"], TEXT)
        # §3.7's pins file names the rule (B) program's binary sha256 (the one the pins file must hold)
        self.assertIn(rec["checkpoint_b_lez040"]["sha256_bin"], TEXT)
        self.assertIn(RELEASE_31, TEXT)
        self.assertIn(RELEASE_31, (ROOT / "docs/image-ids.md").read_text())
        # the kept ids are also what deploy_core.py pins and what the v0.4.0 records hold (ADR 0067)
        core = runpy.run_path(str(ROOT / "vault/script/deploy_core.py"))
        self.assertEqual(core["IDS_31"]["checkpoint_b_lez040"], rec["checkpoint_b_lez040"]["image_id"])
        self.assertEqual(core["IDS_31"]["checkpoint_lez040"], rec["checkpoint_lez040"]["image_id"])
        self.assertEqual(core["IDS_31"]["release"], RELEASE_31)

    def test_docs_image_ids_points_at_the_tables(self):
        text = (ROOT / "docs/image-ids.md").read_text()
        self.assertIn("lez/results/v0.4.1/ids-v0.4.1.tsv", text)
        self.assertIn("not rebuilt for v0.4.1", text)   # the kept checkpoint programs and release_31 (ADR 0067)
        self.assertIn("lez/results/v0.4.1/ids-v0.4.1.tsv", TEXT)
        self.assertIn("docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/", TEXT)


class Pairing(unittest.TestCase):
    """deploy_core.py's v0.4.1 pairing, as the runbook's §1 box and §3.7 offline check describe it."""

    def test_lez041_bridges(self):
        rec = v041_records()
        core = runpy.run_path(str(ROOT / "vault/script/deploy_core.py"))
        self.assertEqual(core["LEZ041_BRIDGES"], {rec["ferrata_bridge"]["image_id"]})
        self.assertEqual(core["V040_GENERATION_BRIDGES"], core["LEZ040_BRIDGES"] | core["LEZ041_BRIDGES"])
        self.assertNotIn(rec["ferrata_bridge"]["image_id"], core["LEZ040_BRIDGES"])   # the v0.4.0 gate keeps its own
        self.assertEqual(core["vault_contract"](core["IDS_31"]["checkpoint_b_lez040"]), "FerrataVaultV040")
        self.assertIn("FerrataVaultV040", TEXT)
        self.assertIn("V040_GENERATION_BRIDGES", TEXT)
        self.assertIn('core["LEZ041_BRIDGES"]', TEXT)   # §3.7's P.json check pairs the v0.4.1 build


class Zone(unittest.TestCase):
    """The zone and the genesis salt: what the runbook says the operator records, and who reads it."""

    def test_the_zone_derivation_and_the_rpc(self):
        self.assertIn("/LEZ/v0.4/GenesisZone", TEXT)
        self.assertIn("getZoneId", TEXT)
        self.assertIn("genesis_zone", TEXT)
        self.assertIn("setup.rs:93", TEXT)
        # the gateway forwards getZoneId on v0.4.1 (without it every client reads the network as v0.4.0)
        gateway = (TESTNET / "host/bin/ferrata-gateway").read_text()
        self.assertIn('elif LEZ_TAG == "v0.4.1":', gateway)
        self.assertIn('"getZoneId"}', gateway)
        need_lez_v041(self)
        # and LEZ v0.4.1 serves it (the runbook's file:line citations are the release's own)
        self.assertIn('#[method(name = "getZoneId")]', (LEZ_V041 / "lez/sequencer/service/rpc/src/lib.rs").read_text())
        self.assertIn("pub fn genesis_zone", (LEZ_V041 / "lez/chain_state/src/apply.rs").read_text())

    def test_where_the_salt_and_the_zone_are_recorded(self):
        # the tree's zone scripts record them for their own runs; the runbook's §3.5 reads the host's home and RPC
        for needle in ("genesis-salt.txt", "zone-id.txt", "/var/lib/ferrata/sequencer/sequencer_config.json",
                      "records/channel-id.txt", "lez041.js", "lezver.rs"):
            self.assertIn(needle, TEXT)
        for lib, fn in (("checkpoint/attestor/zone-lib.sh", "zl_home_genesis_salt"),
                        ("deploy/testnet/lez-tag.sh", "lez_home_genesis_salt")):
            self.assertIn(fn, (ROOT / lib).read_text())
        # the salt's form (32 bytes, hex) and the redeploy-gets-a-new-zone caution
        self.assertIn("^[0-9a-f]{64}$", TEXT)
        self.assertIn("new salt, hence a new zone", TEXT)

    def test_what_is_not_pinned(self):
        # the built-in ids are pinned nowhere
        self.assertIn("pins none of their image ids", TEXT)

    def test_the_zone_pins_the_runbook_names_exist(self):
        # §3.5's pins are the clients' own: the wallet's config key, the CLI's variable, the module's field
        for needle, rel, code in (
                ('"zoneId"', "deploy/testnet/web/wallet/net.js", "zoneId"),
                ("FERRATA_ZONE_ID", "cli/src/lezver.rs", 'std::env::var("FERRATA_ZONE_ID")'),
                ("zone_id", "modules/ferrata_bridge_module/rust-lib/calls/src/net.rs", "pub zone_id: Option<&'static str>")):
            self.assertIn(needle, TEXT)
            self.assertIn(code, (ROOT / rel).read_text(), rel)
        self.assertIn("cfg.zoneId", (ROOT / "deploy/testnet/web/wallet/app.js").read_text())
        # web-config.py does not write the key yet, and the runbook says so exactly while that holds
        writes = "zoneId" in (ROOT / "deploy/testnet/web-config.py").read_text()
        self.assertEqual("`web-config.py` does not write it yet" in TEXT, not writes)


class LoaderCaps(unittest.TestCase):
    """The loader's caps as the runbook names them and load-limits.py enforces them (LEZ #1165)."""

    def test_the_caps(self):
        text = (ROOT / "lez/scripts/load-limits.py").read_text()
        segments = int(re.search(r"^MAX_LOAD_SEGMENTS = (\d+)$", text, re.M).group(1))
        memory = re.search(r"^MAX_LOADABLE_MEMORY = (.+)$", text, re.M).group(1)
        self.assertEqual(segments, 8)
        self.assertEqual(memory, "4 << 20")
        self.assertIn("8 `PT_LOAD`", TEXT)
        self.assertIn("4 MiB", TEXT)
        need_lez_v041(self)
        # LEZ v0.4.1's loader states them, at the lines the runbook cites
        lib = (LEZ_V041 / "lee/program_loader/src/lib.rs").read_text()
        self.assertIn("pub const MAX_LOAD_SEGMENTS: usize = 8;", lib)
        self.assertIn("pub const MAX_LOADABLE_MEMORY: u64 = 4 << 20;", lib)

    def test_the_deployers_refuse_over_the_caps(self):
        for script in ("deploy-programs.sh", "deploy-extra-programs.sh"):
            text = (TESTNET / script).read_text()
            self.assertIn('if [ "$LEZ_TAG" = v0.4.1 ]', text)
            self.assertIn("load-limits.py", text)
        self.assertIn("load-limits.py", TEXT)
        # every guest the redeploy deploys is under them (the record measures each)
        under = re.search(r"at most\s*\n?5 `PT_LOAD`", TEXT) or re.search(r"5 `PT_LOAD`", TEXT)
        self.assertTrue(under)
        self.assertIn("test_load_limits_guard.py", TEXT)


class LezBuiltins(unittest.TestCase):
    """LEZ's own built-in programs and privacy circuit: the runbook names their v0.4.1 artifact sha256s (measured from
    the release's tree when it is present beside this one) and says their image ids must be measured, not carried."""

    # the label the runbook gives each artifact, and the artifact in LEZ v0.4.1's tree
    ARTIFACTS = (("circuit", "artifacts/lee/privacy_preserving_circuit/privacy_preserving_circuit.bin"),
                 ("bridge", "artifacts/lez/programs/bridge.bin"), ("clock", "artifacts/lez/programs/clock.bin"),
                 ("fee", "artifacts/lez/programs/fee.bin"),
                 ("sequencer_stake", "artifacts/lez/programs/sequencer_stake.bin"),
                 ("system_upgrader", "artifacts/lez/programs/system_upgrader.bin"))

    def test_the_artifact_hashes(self):
        # the runbook names the artifacts' directory and each one's sha256 by its short label
        self.assertIn("artifacts/lee/privacy_preserving_circuit/privacy_preserving_circuit.bin", TEXT)
        self.assertIn("artifacts/lez/programs/", TEXT)
        for label, rel in self.ARTIFACTS:
            with self.subTest(artifact=rel):
                m = re.search(rf"{label} `([0-9a-f]{{64}})`", " ".join(TEXT.split()))   # line wraps folded
                self.assertIsNotNone(m, f"the runbook does not name {rel}'s sha256")
                if (LEZ_V041 / rel).exists():
                    self.assertEqual(m.group(1),
                                     hashlib.sha256((LEZ_V041 / rel).read_bytes()).hexdigest(),
                                     f"{rel}: not LEZ v0.4.1's artifact")
                else:
                    self.skipTest(f"{LEZ_V041} is not present beside this tree (measured when it is)")

    def test_measured_not_carried(self):
        self.assertIn("r0vm --elf", TEXT)
        self.assertIn("getProgramIds", TEXT)
        self.assertIn("registry_builtins.js", TEXT)


class Commands(unittest.TestCase):
    """The commands and records the runbook cites, and what it must not claim."""

    def test_the_gates_command(self):
        self.assertIn("python3 -I\ndeploy/testnet/v040-gates.py --tag v0.4.1 --programs \"$PROGRAMS_DIR\" --art \"$ART\" --bridge-bin \"$BRIDGE_BIN\"\n--programs31 \"$P31\" --web \"$WEB_TGZ\"",
                      TEXT)
        self.assertIn("--tag v0.4.1", TEXT)
        self.assertIn("deploy/testnet/tests/test_v041_pins.py", TEXT)

    def test_the_zone_bridge_record_and_its_check(self):
        self.assertIn("e2e/runs/zone-bridge-v041/", TEXT)
        self.assertIn("python3 -I scripts/verify.py lez041-run-zone-bridge", TEXT)
        # a hard gate; the runbook says it passes exactly while the record is in the tree
        self.assertIn("zone-bridge-v041", TEXT)
        recorded = (ROOT / "e2e/runs/zone-bridge-v041/checkpoint/burns.json").is_file()
        self.assertEqual("it passes on this tree" in TEXT, recorded)
        self.assertEqual("this gate fails today and the network must not be" in TEXT, not recorded)

    def test_the_round_trip_and_the_unchanged_steps(self):
        self.assertIn("V041-LIVE-ROUNDTRIP.md", TEXT)
        self.assertIn("V040-LIVE-ROUNDTRIP.md", TEXT)
        self.assertIn("V040-REDEPLOY.md", TEXT)
        # the steps the runbook defers to the v0.4.0 redeploy's, and the ones it writes out
        for section in ("§3.1", "§3.2", "§3.3", "§3.4", "§3.5", "§3.6", "§3.7", "§3.8", "§3.9", "§2.4", "§5"):
            self.assertIn(section, TEXT)

    def test_the_tables_the_runbook_reads(self):
        for needle in ("lez/results/v0.4.1/image-ids.md", "scripts/verify.py lez041-image-ids",
                       "vault/script/params/sepolia-v040.template.json", "sepolia-v040.template.json"):
            self.assertIn(needle, TEXT)

    def test_the_citations_name_the_tests_that_hold_them(self):
        # §2.1's IDL sentence and §2.3's pins sentence cite the tests that hold them on v0.4.1: the IDL is
        # test_v041_install_paths.py's InstallWebIdl (test_install_web.py is the v0.4.0 form), and install-bridge.sh's
        # pin checks under the v0.4.1 tag are test_bridge_tag.py's v0.4.1 case (no other test runs the installer with
        # the tag)
        idl = (ROOT / "deploy/testnet/tests/test_v041_install_paths.py").read_text()
        self.assertIn("class InstallWebIdl", idl)
        self.assertIn("`test_v041_install_paths.py`’s `InstallWebIdl`", TEXT)
        tag = (ROOT / "deploy/testnet/tests/test_bridge_tag.py").read_text()
        self.assertIn("def test_v041_takes_the_operator_s_pins_before_installing", tag)
        self.assertIn("`test_v041_takes_the_operator_s_pins_before_installing`", TEXT)


class BridgeBuilds(unittest.TestCase):
    """§2.3's split of the installer's five binaries — which are v0.4.1 builds and which v0.4.0's — held to the code
    that makes it so (the runbook said "all unchanged from v0.4.0" before, which §3.7 and the live round trip
    contradicted)."""

    def test_the_v041_builds_the_runbook_names(self):
        self.assertIn("two are **v0.4.1 builds**", TEXT)
        self.assertIn("`crown-driver` and `ferrata-relayer` are the v0.4.1 builds", TEXT)   # §3.7 agrees
        self.assertIn("No gate checks the two today", TEXT)
        # crown-driver: under lez-041 it speaks the v0.4.1 bridge program and refuses any other (the check
        # ferrata-bridge-configure's config-id makes), so the driver the redeploy stages must be that build
        crown = (ROOT / "lez/crown/driver/src/crown.rs").read_text()
        m = re.search(r'#\[cfg\(feature = "lez-041"\)\]\npub const BRIDGE_IMAGE_ID: &str = "([0-9a-f]{64})";', crown)
        self.assertIsNotNone(m, "crown-driver has no lez-041 BRIDGE_IMAGE_ID")
        self.assertEqual(m.group(1), v041_records()["ferrata_bridge"]["image_id"].removeprefix("0x"))
        self.assertIn("check_bridge_image", crown)
        self.assertIn("crown-driver config-id", (TESTNET / "host/bin/ferrata-bridge-configure").read_text())
        # ferrata-relayer: the same binary is the gas-drop relayer, whose unit runs it with --sequencer, and with a
        # sequencer the relayer checks the network's LEZ at startup (cli/src/lezver.rs check_for) — a v0.4.0 build
        # refuses a v0.4.1 network there
        unit = (TESTNET / "host/systemd/ferrata-gasdrop.service").read_text()
        self.assertRegex(unit, r"(?m)^ExecStart=/opt/ferrata/bin/ferrata-relayer --gas-drops-only --sequencer ", unit)
        relayerd = (ROOT / "cli/src/relayerd.rs").read_text()
        self.assertIn("if let (Some(rpc), None) = (&cli.sequencer, &cli.lez_devnet)", relayerd)
        self.assertIn("crate::lezver::require(rpc).await?", relayerd)

    def test_the_unchanged_three(self):
        # monitor reads the zone only through the node view it is given (no LEZ dependency, no tag feature) and the
        # attestor and realblocks-crown are the lez-0-4-0 builds: §2.3 must not name any of the three as a v0.4.1 build
        self.assertNotIn("upstream", (ROOT / "monitor/Cargo.toml").read_text())
        for needle in ("`ferrata_attestor` and\n   `realblocks-crown`", "`monitor`, which reads the zone only through"):
            self.assertIn(needle, TEXT)


class RunbookShell(unittest.TestCase):
    """The runbook's own commands, checked past `bash -n`: the tool calls inside them, run here against stand-ins.

    Each test is one class of error found in review round 6: a payload whose inner python one-liner was wrong
    though the shell parsed it (§3.5's salt reading); a command handing a tool a directory holding files the tool
    refuses (§2.1's loader caps on the staged programs dir, which holds its SHA256SUMS); the runbook's gate
    catalogue and its claims about a script's v0.4.1 path not matching the committed script; and a named tool or
    subcommand that does not exist.
    """

    def sh_block(self, needle):
        """The first ```sh block of the runbook that contains `needle`."""
        for b in re.findall(r"^```sh\n(.*?)^```$", TEXT, re.M | re.S):
            if needle in b:
                return b
        self.fail(f"no sh block of the runbook names {needle!r}")

    def test_3_5_reads_the_home_s_salt_and_the_zone(self):
        # §3.5's salt and zone block, run as the host would run it (the payload of its "$D" sh line, the
        # /var/lib/ferrata paths under a scratch root, a stand-in curl answering getZoneId): it must record both
        # values, and stop on a home with no salt, a malformed salt and a sequencer that answers no zone id.
        block = self.sh_block("genesis-salt.txt")
        line = next(l for l in block.splitlines() if l.startswith('"$D" sh '))
        self.assertTrue(line.endswith("'"), "§3.5's salt command is not one \"$D\" sh '...' line")
        payload = line[len('"$D" sh \''):-1]
        with tempfile.TemporaryDirectory(prefix="test-v041-pins-", dir=SCRATCH) as d:
            d = pathlib.Path(d)
            home = d / "var-lib-ferrata"
            (home / "sequencer").mkdir(parents=True)
            (home / "bin").mkdir()
            # stand-ins for the root-only calls the payload makes on the host (it runs there as root over SSM)
            (home / "bin" / "install").write_text('#!/usr/bin/env bash\nmkdir -p "${@: -1}"\n')
            (home / "bin" / "chown").write_text("#!/usr/bin/env bash\nexit 0\n")
            (home / "bin" / "curl").write_text('#!/usr/bin/env bash\nprintf \'%s\' "$CURL_ANSWER"\n')
            for f in ("install", "chown", "curl"):
                (home / "bin" / f).chmod(0o755)
            zone = "a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"
            salt = "b" * 64

            def run(config, answer):
                (home / "sequencer" / "sequencer_config.json").write_text(config)
                r = subprocess.run(["bash", "-c", payload.replace("/var/lib/ferrata", str(home))],
                                   capture_output=True, text=True, timeout=30,
                                   env={**os.environ, "PATH": f"{home / 'bin'}:{os.environ['PATH']}",
                                        "CURL_ANSWER": answer})
                return r

            import json
            r = run(json.dumps({"genesis": {"salt": salt}}),
                    '{"jsonrpc":"2.0","id":1,"result":"' + zone + '"}')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual((home / "status/zone/genesis-salt.txt").read_text(), salt + "\n")
            self.assertEqual((home / "status/zone/zone-id.txt").read_text(), zone + "\n")
            self.assertIn(f"genesis salt {salt}; its zone is {zone}", r.stdout)
            # a home whose config has no genesis, a salt in the wrong form, and a sequencer that answers no zone
            for config, answer, why in ((json.dumps({"home": "x"}), '{"result": "' + zone + '"}', "no genesis"),
                                        (json.dumps({"genesis": {"salt": "zz"}}), '{"result": "' + zone + '"}',
                                         "malformed salt"),
                                        (json.dumps({"genesis": {"salt": salt}}),
                                         '{"error": {"code": -32601, "message": "Method not found"}}', "no zone id"),
                                        (json.dumps({"genesis": {"salt": salt}}), '{"result": "0x1234"}',
                                         "a zone id in the wrong form")):
                with self.subTest(case=why):
                    r = run(config, answer)
                    self.assertNotEqual(r.returncode, 0, f"{why}: the block let it pass\n" + r.stdout + r.stderr)

    def test_2_1_load_limits_takes_the_guests_not_the_staged_dir(self):
        # §2.1's loader-cap line, run on a stand-in programs dir (a guest under the caps beside the SHA256SUMS the
        # same block checks): the runbook must name the guests, for the tool measures every file of a directory it
        # is given and refuses one that is no ELF (exit 2) — the dir itself would always fail the check.
        self.assertIn('python3 -I lez/scripts/load-limits.py "$PROGRAMS_DIR"/*.bin', TEXT)
        line = next(l for l in TEXT.splitlines() if "load-limits.py" in l and "PROGRAMS_DIR" in l)
        command = line.split("#")[0].strip()
        with tempfile.TemporaryDirectory(prefix="test-v041-pins-", dir=SCRATCH) as d:
            d = pathlib.Path(d)
            guest = bytearray(52)                       # an ELF32, little-endian, two PT_LOAD segments
            guest[0:4] = b"\x7fELF"; guest[4] = 1; guest[5] = 1
            struct.pack_into("<I", guest, 28, 52)       # e_phoff
            struct.pack_into("<H", guest, 42, 32)       # e_phentsize
            struct.pack_into("<H", guest, 44, 2)        # e_phnum
            for _ in range(2):
                ph = bytearray(32)
                struct.pack_into("<I", ph, 0, 1)        # p_type: PT_LOAD
                struct.pack_into("<I", ph, 20, 4096)    # p_memsz
                guest += ph
            (d / "ferrata_lez.bin").write_bytes(guest)
            (d / "SHA256SUMS").write_text("0000000000000000000000000000000000000000000000000000000000000000  x\n")
            r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=30, cwd=ROOT,
                               env={**os.environ, "PROGRAMS_DIR": str(d)})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(r.stdout.rstrip("\n").endswith("\tok"), r.stdout)
            r = subprocess.run([sys.executable, "-I", str(ROOT / "lez/scripts/load-limits.py"), str(d)],
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2, "the bare directory must fail the tool (SHA256SUMS is no ELF)")

    def test_the_gate_catalogue_is_the_gates_script_s_own(self):
        # §2.0's list must be the gates the committed script runs on --tag v0.4.1 (its gate names, not others), and
        # §6 must name the records those gates want that this tree does not hold
        src = (TESTNET / "v040-gates.py").read_text()
        block = re.search(r"GATES_V041 = \((.*?)\n\n\nGATES = ", src, re.S).group(1)
        names = re.findall(r'\("([a-z0-9-]+)",', block)
        self.assertGreater(len(names), 10)
        catalogue = TEXT.split("Its gates are")[1].split("Tests:")[0]
        named = set(re.findall(r"`([a-z0-9-]+)`", catalogue))
        self.assertLessEqual(set(names), named, f"§2.0 does not name the gate(s) {sorted(set(names) - named)}")
        for needle in ("`roundtrip-v041`", "`zone-pins`", "fork-rehearsal-v041-f1", "ci-sequencer-attest-v041"):
            self.assertIn(needle, TEXT, needle)
        self.assertNotIn("Being written now", TEXT)   # the gates script's --tag v0.4.1 runs (test_v041_gates.py)

    def test_the_runbook_s_deploy_sh_claims_match_the_script(self):
        # §3.4/§6 must say what deploy.sh does on v0.4.1: the run subcommand replaces the host's provision.sh and
        # lez-tag.sh before fetching again and stops at a failed stage, as on v0.4.0 (the script's own run case);
        # bundle checks the seven programs against v0.4.1's table and refuses at its host-artifact branch
        src = (TESTNET / "deploy.sh").read_text()
        run_case = re.search(r"\n  run\) shift\n(.*?)\n  programs\)", src, re.S).group(1)
        self.assertIn('if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then', run_case)
        bundle_case = re.search(r"\n  bundle\)\n(.*?)\n  provision\)", src, re.S).group(1)
        self.assertIn('elif [ "$LEZ_TAG" = v0.4.1 ]; then', bundle_case)
        self.assertIn("ids-v0.4.1.tsv", bundle_case)
        self.assertIn("refuse", bundle_case.lower())
        folded = " ".join(TEXT.split())   # line wraps folded: the claims, not their wrapping
        self.assertIn("`deploy.sh run` does on v0.4.1 what it does on v0.4.0", folded)
        self.assertIn("pipefail", folded)
        self.assertIn("host-artifact branch", folded)

    def test_2_2_prints_each_staged_binary_and_fails_on_a_missing_one(self):
        # §2.2's executability loop, run against a stand-in $ART: each staged binary is printed, and the line fails
        # (and names the missing file) when one is — the loop it replaces tested the same thing but discarded every
        # result, so a missing binary passed unseen
        line = next(l for l in TEXT.splitlines() if "miss=0; for f in ferrata-day1" in l)
        command = line.strip()
        names = ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata", "ferrata-relayer",
                 "ferrata-gasdrop", "seqnet-fund")
        with tempfile.TemporaryDirectory(prefix="test-v041-pins-", dir=SCRATCH) as d:
            art = pathlib.Path(d)
            for name in names:
                (art / name).write_text("#!/bin/sh\n")
                (art / name).chmod(0o755)

            def run():
                return subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=30,
                                       env={**os.environ, "ART": str(art)})

            r = run()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual([f"staged: {art}/{n}" for n in names], r.stdout.splitlines())
            (art / "seqnet-fund").unlink()
            r = run()
            self.assertNotEqual(r.returncode, 0, "a missing binary must fail the line\n" + r.stdout + r.stderr)
            self.assertIn(f"STOP: not an executable: {art}/seqnet-fund", r.stderr)

    def test_3_4_prints_the_commit_and_stops_on_another(self):
        # §3.4's read-back command, run with stand-ins for the host's tools and files (a git that answers the commit
        # the test chooses): it prints the commit the v0.4.1 source is at, and stops with a STOP naming both commits
        # when the source is at another — the `test` it replaced discarded its own result, so a wrong source passed
        # unseen and the reads after it ran anyway
        block = self.sh_block("lez-v0.4.1 rev-parse HEAD")
        line = next(l for l in block.splitlines() if l.startswith('"$D" sh '))
        self.assertTrue(line.endswith("'"), "§3.4's read-back command is not one \"$D\" sh '...' line")
        payload = line[len('"$D" sh \''):-1]
        with tempfile.TemporaryDirectory(prefix="test-v041-pins-", dir=SCRATCH) as d:
            root = pathlib.Path(d)
            (root / "bin").mkdir()
            for name, text in (("git", '#!/bin/sh\nprintf \'%s\\n\' "$GIT_COMMIT"\n'),
                               ("r0vm", "#!/bin/sh\necho 'r0vm 3.1.0'\n")):
                (root / "bin" / name).write_text(text)
                (root / "bin" / name).chmod(0o755)
            (root / "bin/bedrock").mkdir()
            (root / "bin/bedrock/metadata.json").write_text('{"release": "0.4.0"}\n')
            for f in ("zone.sha256", "ferrata.sha256", "explorer.sha256", "host-art.sha256"):
                (root / "bin" / f).write_text("0" * 64 + "  " + f + "\n")
            (root / "programs").mkdir()
            (root / "programs/ferrata_lez.bin").write_bytes(b"\x7fELF")
            payload = payload.replace("/opt/ferrata", str(root))
            env = {**os.environ, "PATH": f"{root / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

            def read_back(commit):
                return subprocess.run(["bash", "-c", payload], capture_output=True, text=True, timeout=30,
                                      env={**env, "GIT_COMMIT": commit})

            r = read_back(V041_COMMIT)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(f"the v0.4.1 source is at {V041_COMMIT}", r.stdout)
            r = read_back("0" * 40)
            self.assertNotEqual(r.returncode, 0, "a source at another commit must stop the command")
            self.assertIn(f"STOP: the v0.4.1 source is at {'0' * 40}, not {V041_COMMIT}", r.stderr)

    def test_the_tools_and_subcommands_the_runbook_names_exist(self):
        # every `ferrata <subcommand>` the runbook names is one the CLI has (Command's variants, kebab-cased), and
        # every relative script path it names in backticks resolves in this tree
        main = (ROOT / "cli/src/main.rs").read_text()
        enum = re.search(r"enum Command \{(.*?)\n\}", main, re.S).group(1)
        variants = {re.sub(r"(?<!^)(?=[A-Z])", "-", v).lower() for v in re.findall(r"^    ([A-Z][A-Za-z0-9]*)[ ,{]", enum, re.M)}
        for sub in set(re.findall(r"`ferrata ([a-z][a-z0-9-]*)[ `]", TEXT)):
            self.assertIn(sub, variants, f"the runbook names ferrata {sub}, which the CLI does not have")
        self.assertNotIn("ferrata lez-read", TEXT)   # the tree's reader is scripts/lez-read.py, no CLI subcommand
        bases = ("", "deploy/testnet/", "deploy/testnet/tests/", "vault/script/", "checkpoint/", "lez/scripts/",
                 "scripts/", "cli/", "deploy/testnet/checkpoint-chain/")
        for path in set(re.findall(r"`([a-z][A-Za-z0-9_./-]*\.(?:py|sh))`", TEXT)):
            self.assertTrue(any((ROOT / b / path).exists() for b in bases),
                            f"the runbook names {path}, which no directory of this tree holds")


if __name__ == "__main__":
    unittest.main(verbosity=2)
