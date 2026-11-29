#!/usr/bin/env python3
"""The tests of scripts/ci/ci_model.py and scripts/ci/check-row-tests.py: that the checks see what CI runs,
and refuse a claim that it runs what it does not. Standard library only; run by CI's links job.

    python3 -I scripts/ci/test_ci_model.py
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ci_model  # noqa: E402

ROOT = ci_model.ROOT
npass = nfail = 0


def check(name, cond):
    global npass, nfail
    if cond:
        npass += 1
        print(f"ok   {name}")
    else:
        nfail += 1
        print(f"FAIL {name}")


# ── The YAML subset ────────────────────────────────────────────────────────────────────────────────
doc = ci_model.load_yaml("""\
name: x   # a comment
on:
  push:
    branches: [main, 'release/*']
  workflow_dispatch:
env:
  A: "1"
jobs:
  one:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4 # TODO: pin
      - name: a block
        run: |
          echo "a: b" # not a comment of the YAML
          cd sub && cargo test --test t
        working-directory: dir
      - run: >
          folded
          text
      - run: 'single ''quoted'' line'
""")
check("yaml: a trailing comment dropped from a plain scalar", doc["name"] == "x")
check("yaml: flow sequence with a quoted item", doc["on"]["push"]["branches"] == ["main", "release/*"])
check("yaml: an empty mapping value", doc["on"]["workflow_dispatch"] is None)
steps = doc["jobs"]["one"]["steps"]
check("yaml: comment after a uses value", steps[0]["uses"] == "actions/checkout@v4")
check("yaml: a literal block keeps its lines and its '#'",
      steps[1]["run"] == 'echo "a: b" # not a comment of the YAML\ncd sub && cargo test --test t\n')
check("yaml: a step's keys after the block", steps[1]["working-directory"] == "dir")
check("yaml: a folded block", steps[2]["run"] == "folded text\n")
check("yaml: a single-quoted scalar", steps[3]["run"] == "single 'quoted' line")

# ── The workflows as CI reads them ─────────────────────────────────────────────────────────────────
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("check_row_tests", HERE / "check-row-tests.py")
crt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(crt)
jobs = ci_model.jobs()
RAW_IF = {n: j.spec.get("if") for n, j in jobs.items() if "if" in j.spec}
FILTERED = {n for n in jobs if crt.main_push_filter(jobs, n)}
for _n in FILTERED:  # read as check-row-tests.py reads them: the path filter holds on every push to main
    jobs[_n].spec = {k: v for k, v in jobs[_n].spec.items() if k != "if"}
tracked = ci_model.tracked_paths()
check("jobs: ci.yml's test job runs on push and pull requests", jobs["test"].on_change)
check("jobs: sequencer.yml's two jobs run on pushes to main (on_change)",
      jobs["sequencer-attest"].on_change and jobs["sequencer-roundtrip"].on_change)


def runs(job, path):
    for cmd in ci_model.trace(jobs[job], tracked):
        if path.endswith(".rs"):
            if ci_model.cargo_runs(cmd, path)[0]:
                return True
        elif path.endswith(".sol"):
            if ci_model.forge_runs(cmd, path)[0]:
                return True
        elif ci_model.invokes(cmd, path, tracked):
            return True
    return False


check("trace: test runs crates/ferrata-spectests/tests/steps.rs (cargo test --workspace at the root)",
      runs("test", "crates/ferrata-spectests/tests/steps.rs"))
check("trace: test runs crates/ferrata-spectests/tests/helios_step_oracle.rs (fast step-path oracle subset)",
      runs("test", "crates/ferrata-spectests/tests/helios_step_oracle.rs"))
check("trace: test does not run lez/harness/tests/public_path.rs (lez/ is its own workspace)",
      not runs("test", "lez/harness/tests/public_path.rs"))
check("trace: roundtrip runs cli/tests/roundtrip_b.rs (through e2e/ci/run.sh, in cli/)",
      runs("roundtrip", "cli/tests/roundtrip_b.rs"))
check("trace: roundtrip runs cli/tests/e2e.rs (through cli/tests/e2e.sh, which sets FERRATA_E2E)",
      runs("roundtrip", "cli/tests/e2e.rs"))
check("trace: roundtrip runs cli/src/privacy.rs's unit tests (the unfiltered --lib suite)",
      runs("roundtrip", "cli/src/privacy.rs"))
check("trace: vault runs vault/test/Migration.t.sol", runs("vault", "vault/test/Migration.t.sol"))
check("trace: vault runs VaultInvariantsB.t.sol (its invariants inherited)",
      runs("vault", "vault/test/invariant/VaultInvariantsB.t.sol"))
privacy_suite = [p for p in tracked if p.startswith("vault/test/") and p.endswith(".t.sol")
                 and "contract PrivacySuite" in (ROOT / p).read_text(encoding="utf-8")]
check("trace: vault leaves PrivacySuite out (--no-match-contract)",
      bool(privacy_suite) and not runs("vault", privacy_suite[0]))
check("trace: lez-harness runs lez/harness/tests/public_path.rs (through scripts/ci/lez-harness.sh --shard, in lez/)",
      runs("lez-harness", "lez/harness/tests/public_path.rs"))
check("trace: lez-harness runs lez/updater/tests/recorded.rs (updater-gate shard)",
      runs("lez-harness", "lez/updater/tests/recorded.rs"))
check("trace: lez-harness runs the updater daemon process demo (updater-gate shard)",
      runs("lez-harness", "lez/updater/dev/demo.sh"))
check("trace: lez-harness runs lez/updater/tests/refusals.rs (updater-privacy shard)",
      runs("lez-harness", "lez/updater/tests/refusals.rs"))
check("trace: lez-harness runs vault/test/PrivacySuite.t.sol (updater-privacy shard via scripts/privacy/run.sh)",
      runs("lez-harness", "vault/test/PrivacySuite.t.sol"))
check("trace: lez-harness does not run lez/harness/tests/residue_experimental.rs (feature residue-experimental)",
      not runs("lez-harness", "lez/harness/tests/residue_experimental.rs"))
check("jobs: lez-full.yml's lez-harness-full is scheduled/manual only (not on_change CI)",
      jobs["lez-harness-full"].workflow.name == "lez-full.yml"
      and not jobs["lez-harness-full"].on_change
      and runs("lez-harness-full", "lez/harness/tests/public_path.rs"))
check("trace: monitor runs monitor/tests/check.rs and monitor/tests/anvil-e2e.sh",
      runs("monitor", "monitor/tests/check.rs") and runs("monitor", "monitor/tests/anvil-e2e.sh"))
check("trace: roundtrip runs cli/tests/gasdrop.rs but not cli/tests/relayer_fork.rs (it reads Sepolia)",
      runs("roundtrip", "cli/tests/gasdrop.rs") and not runs("roundtrip", "cli/tests/relayer_fork.rs"))
check("trace: witness-independence runs the bridge core's tests (tests/inbound.rs)",
      runs("witness-independence", "bridge/crates/ferrata-bridge-core/tests/inbound.rs"))
check("trace: links runs scripts/ci/check-unaudited.sh", runs("links", "scripts/ci/check-unaudited.sh"))
check("trace: links does not run scripts/ci/sequencer-attest.sh", not runs("links", "scripts/ci/sequencer-attest.sh"))
check("trace: sequencer-attest runs scripts/ci/sequencer-attest.sh; sequencer-roundtrip runs scripts/ci/sequencer-roundtrip.sh",
      runs("sequencer-attest", "scripts/ci/sequencer-attest.sh")
      and runs("sequencer-roundtrip", "scripts/ci/sequencer-roundtrip.sh"))

# ── cargo and forge selection on commands made up here ─────────────────────────────────────────────
C = ci_model.Cmd
e2e = "cli/tests/e2e.rs"
check("cargo: --no-run runs nothing",
      not ci_model.cargo_runs(C(["cargo", "test", "--test", "e2e", "--no-run"], "cli", {"FERRATA_E2E": "1"}, "t"), e2e)[0])
check("cargo: the test's own gate unset (FERRATA_E2E)",
      not ci_model.cargo_runs(C(["cargo", "test", "--test", "e2e"], "cli", {}, "t"), e2e)[0])
check("cargo: the gate set",
      ci_model.cargo_runs(C(["cargo", "test", "--test", "e2e"], "cli", {"FERRATA_E2E": "1"}, "t"), e2e)[0])
check("cargo: a name filter matching nothing in the file",
      not ci_model.cargo_runs(C(["cargo", "test", "--test", "e2e", "--", "zz_no_such_test"], "cli", {"FERRATA_E2E": "1"}, "t"), e2e)[0])
check("cargo: another package selected",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "ferrata-core"], ".", {}, "t"), "crates/ferrata-spectests/tests/steps.rs")[0])
check("cargo: --lib leaves integration tests out",
      not ci_model.cargo_runs(C(["cargo", "test", "--workspace", "--lib"], ".", {}, "t"), "crates/ferrata-spectests/tests/steps.rs")[0])
check("cargo: an unknown directory proves nothing",
      not ci_model.cargo_runs(C(["cargo", "test"], None, {}, "t"), "crates/ferrata-spectests/tests/steps.rs")[0])
check("forge: --match-path leaves other files out",
      not ci_model.forge_runs(C(["forge", "test", "--match-path", "test/Migration*.t.sol"], "vault", {}, "t"), "vault/test/Refund.t.sol")[0])
check("forge: --match-path keeps its own",
      ci_model.forge_runs(C(["forge", "test", "--match-path", "test/Migration*.t.sol"], "vault", {}, "t"), "vault/test/MigrationFailsafe.t.sol")[0])
check("forge: --match-test matching no function of the file",
      not ci_model.forge_runs(C(["forge", "test", "--match-test", "zz_no_such_test"], "vault", {}, "t"), "vault/test/Refund.t.sol")[0])

check("cargo: a name filter matching the module path of a file under src/ (cargo test --lib relayer)",
      ci_model.cargo_runs(C(["cargo", "test", "--lib", "relayer"], "cli", {}, "t"), "cli/src/relayer.rs")[0])
check("cargo: a filter naming the module path, an inner module and a function",
      ci_model.cargo_runs(C(["cargo", "test", "--lib", "relayer::tests::temporary_failures"], "cli", {}, "t"),
                          "cli/src/relayer.rs")[0])
check("cargo: a filter matching another module's path does not select this file",
      not ci_model.cargo_runs(C(["cargo", "test", "--lib", "privacy"], "cli", {}, "t"), "cli/src/relayer.rs")[0])
check("trace: roundtrip runs cli/src/relayer.rs's tests (cargo test --lib relayer in cli/)",
      runs("roundtrip", "cli/src/relayer.rs"))
check("cargo: a file compiled only with a feature the command leaves off (lez/updater/tests/recorded.rs)",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "ferrata-updater"], "lez", {}, "t"),
                              "lez/updater/tests/recorded.rs")[0])
check("cargo: the same file with the feature on",
      ci_model.cargo_runs(C(["cargo", "test", "-p", "ferrata-updater", "--features", "harness"], "lez", {}, "t"),
                          "lez/updater/tests/recorded.rs")[0])
# M1: bin targets and doc-tests are distinguished from --lib
BIN_TEST = "#[test]\nfn bin_unit_test_added() { assert!(false); }\n"
DOC_TEST = "/// ```\n/// assert!(false);\n/// ```\npub fn doc_added() {}\n"
TEXT_DOC = "//! ```text\n//! not rust\n//! ```\npub fn plain() {}\n"
check("cargo: --lib does not run #[test] in src/main.rs (ferrata-updater)",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "ferrata-updater", "--features", "harness", "--lib"], "lez", {}, "t"),
                              "lez/updater/src/main.rs", text=BIN_TEST)[0])
check("cargo: --bins and --bin ferrata-updater do run #[test] in src/main.rs",
      ci_model.cargo_runs(C(["cargo", "test", "-p", "ferrata-updater", "--features", "harness", "--bins"], "lez", {}, "t"),
                          "lez/updater/src/main.rs", text=BIN_TEST)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "ferrata-updater", "--features", "harness", "--bin", "ferrata-updater"], "lez", {}, "t"),
                              "lez/updater/src/main.rs", text=BIN_TEST)[0])
check("cargo: --lib does not run #[test] in src/bin/tables.rs; --bins does",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--lib"], "lez", {}, "t"),
                              "lez/harness/src/bin/tables.rs", text=BIN_TEST)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--bins"], "lez", {}, "t"),
                              "lez/harness/src/bin/tables.rs", text=BIN_TEST)[0])
check("cargo: --lib does not run doc-tests in src/lib.rs; --doc and unsharded cargo test do",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--lib"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=DOC_TEST)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=DOC_TEST)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=DOC_TEST)[0])
check("cargo: --doc ignores non-Rust ```text blocks and does not run #[test]-only files",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=TEXT_DOC)[0]
      and not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                                  "lez/harness/src/lib.rs", text=BIN_TEST)[0])
check("cargo: --doc honours name filters and --skip",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc", "--", "zz_no_such_doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=DOC_TEST)[0]
      and not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc", "--", "--skip", "doc_added"], "lez", {}, "t"),
                                  "lez/harness/src/lib.rs", text=DOC_TEST)[0])
# N3: ~~~ fences, /** */ / /*! */ block docs, and literal #[doc = "..."] attributes
TILDE_DOC = "/// ~~~rust\n/// assert!(false);\n/// ~~~\npub fn tilde() {}\n"
TILDE_TEXT = "/// ~~~text\n/// not rust\n/// ~~~\npub fn plain_tilde() {}\n"
BLOCK_OUTER_DOC = "/**\n * ```\n * assert!(false);\n * ```\n */\npub fn block_doc() {}\n"
BLOCK_INNER_DOC = "/*!\n * ~~~\n * assert!(false);\n * ~~~\n */\n"
BLOCK_TEXT_DOC = "/**\n * ```text\n * not rust\n * ```\n */\npub fn block_text() {}\n"
ATTR_DOC = '#[doc = "```\\nassert!(false);\\n```"]\npub fn attr_doc() {}\n'
ATTR_SPLIT_DOC = '#[doc = "```"]\n#[doc = "assert!(false);"]\n#[doc = "```"]\npub fn attr_split() {}\n'
ATTR_RAW_DOC = '#![doc = r#"\n~~~rust\nassert!(false);\n~~~\n"#]\n'
NON_DOC_FORMS = (
    "//// ```\n//// assert!(false);\n//// ```\n"
    "/* ```\nassert!(false);\n``` */\n"
    "/*** ```\nassert!(false);\n``` */\n"
    'const S: &str = "/// ```\\n/// assert!(false);\\n/// ```";\n'
    'const R: &str = r#"/**\n```\nassert!(false);\n```\n*/"#;\n'
)
check("cargo: --doc detects ~~~ fences and /** */ / /*! */ block doc comments (and ignores non-Rust text fences)",
      ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                          "lez/harness/src/lib.rs", text=TILDE_DOC)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=BLOCK_OUTER_DOC)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=BLOCK_INNER_DOC)[0]
      and not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                                  "lez/harness/src/lib.rs", text=TILDE_TEXT)[0]
      and not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                                  "lez/harness/src/lib.rs", text=BLOCK_TEXT_DOC)[0])
check("cargo: --doc detects literal #[doc = \"...\"] (single, split, and raw-string) doc-tests",
      ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                          "lez/harness/src/lib.rs", text=ATTR_DOC)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=ATTR_SPLIT_DOC)[0]
      and ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=ATTR_RAW_DOC)[0])
check("cargo: --doc ignores non-doc comments (////, /* */, /*** */) and doc-like text inside string literals",
      not ci_model.cargo_runs(C(["cargo", "test", "-p", "harness", "--doc"], "lez", {}, "t"),
                              "lez/harness/src/lib.rs", text=NON_DOC_FORMS)[0])
check("trace: lez-harness runs bin unit tests and lib doc-tests when present",
      any(ci_model.cargo_runs(c, "lez/updater/src/main.rs", text=BIN_TEST)[0] for c in ci_model.trace(jobs["lez-harness"], tracked))
      and any(ci_model.cargo_runs(c, "lez/harness/src/bin/tables.rs", text=BIN_TEST)[0] for c in ci_model.trace(jobs["lez-harness"], tracked))
      and any(ci_model.cargo_runs(c, "lez/harness/src/lib.rs", text=DOC_TEST)[0] for c in ci_model.trace(jobs["lez-harness"], tracked)))
# L4: --exact matches full test path, not substring
UPD_REC = ["cargo", "test", "-p", "ferrata-updater", "--features", "harness", "--locked", "--test", "recorded"]
check("cargo: --exact matches exact test name and refuses substring prefix",
      ci_model.cargo_runs(C(UPD_REC + ["--", "--exact", "gate_two_honest_one_adversary"], "lez", {"RISC0_DEV_MODE": "1"}, "t"),
                          "lez/updater/tests/recorded.rs")[0]
      and not ci_model.cargo_runs(C(UPD_REC + ["--", "--exact", "gate_two"], "lez", {"RISC0_DEV_MODE": "1"}, "t"),
                                  "lez/updater/tests/recorded.rs")[0])
check("cargo: --exact --skip ignores non-exact prefix and skips exact match",
      ci_model.cargo_runs(C(UPD_REC + ["--", "--exact", "--skip", "gate_two"], "lez", {"RISC0_DEV_MODE": "1"}, "t"),
                          "lez/updater/tests/recorded.rs")[0]
      and not ci_model.cargo_runs(C(UPD_REC + ["--", "--exact", "--skip", "gate_two_honest_one_adversary"], "lez", {"RISC0_DEV_MODE": "1"}, "t"),
                                  "lez/updater/tests/recorded.rs")[0])
# L3: ci_model trace for lez-harness matches check-lez-shards.py build_shard_plan for every shard
shard_mod = ci_model._shard_planner()
shard_map = __import__("json").loads((HERE / "lez-harness-shards.json").read_text(encoding="utf-8"))
planned_cargos = []
for sname in shard_map["shards"]:
    for step in shard_mod.build_shard_plan(shard_map, sname, build_only=False):
        if step["argv"][0] == "cargo":
            planned_cargos.append((step["cwd"], step["argv"]))
traced_cargos = [
    (c.cwd, c.argv) for c in ci_model.trace(jobs["lez-harness"], tracked)
    if c.argv and c.argv[0] == "cargo" and "test" in c.argv and "--no-run" not in c.argv
    and "scripts/privacy/run.sh" not in c.origin
]
check("trace: lez-harness traced cargo commands equal check-lez-shards.py build_shard_plan across all shards",
      traced_cargos == planned_cargos)
FG = ci_model.feature_gates
check("features: #![cfg(feature)] gates the whole file", FG('#![cfg(feature = "a")]\n#[test]\nfn x() {}\n', set()) == ("a", set(), 0))
check("features: ... unless the feature is on", FG('#![cfg(feature = "a")]\n#[test]\nfn x() {}\n', {"a"}) == (None, set(), 1))
check("features: #[cfg(feature)] on one test of two",
      FG('#[cfg(feature = "b")]\n#[test]\nfn x() {}\n#[test]\nfn y() {}\n', set()) == (None, {"b"}, 1))
check("features: a gated module's tests, braces counted",
      FG('#[cfg(feature = "c")]\nmod t {\n    #[test]\n    fn x() { if true {} }\n}\n', set()) == (None, {"c"}, 0))
check("features: a test after a gated module is not gated",
      FG('#[cfg(feature = "c")]\nmod t {\n    #[test]\n    fn x() {}\n}\n#[test]\nfn y() {}\n', set()) == (None, {"c"}, 1))

# ── Silent non-runs and masked failures: what the static model must not count ────────────────────────
# Each check below fails under one of the checker mutants a review found surviving (feature-file-only,
# no-ignore-check, sh-skip-filter, sh-or-true, sh-no-devmode, sh-exit-early, yml-build-only, yml-step-if-false,
# yml-continue-on-error): synthetic jobs and texts, the real lez-harness script where a job calls it.
PUBLIC = "lez/harness/tests/public_path.rs"
LEZ_CMD = ["cargo", "test", "-p", "harness", "--locked"]


def synthetic_job(steps, **keys):
    return ci_model.Job(ROOT / ".github" / "workflows" / "ci.yml", "synthetic",
                        {"runs-on": "ubuntu-latest", "steps": steps, **keys}, {"on": {"push": None}})


def job_runs(job, path):
    for cmd in ci_model.trace(job, tracked):
        if (ci_model.cargo_runs(cmd, path)[0] if path.endswith(".rs") else ci_model.invokes(cmd, path, tracked)):
            return True
    return False


SCRIPT_STEP = {"name": "suites", "run": "scripts/ci/lez-harness.sh"}
check("guard: lez-harness.sh with no argument runs the harness's tests (the baseline of the checks below)",
      job_runs(synthetic_job([SCRIPT_STEP]), PUBLIC))
check("guard: a job whose only step is `lez-harness.sh build` runs no test (the script exits after its build)",
      not job_runs(synthetic_job([{"run": "scripts/ci/lez-harness.sh build"}]), PUBLIC))
check("guard: a step with `if: ${{ false }}` counts for nothing",
      not job_runs(synthetic_job([{**SCRIPT_STEP, "if": "${{ false }}"}]), PUBLIC))
check("guard: a step with `if: always()` still counts", job_runs(synthetic_job([{**SCRIPT_STEP, "if": "always()"}]), PUBLIC))
check("guard: a step with `continue-on-error: true` counts for nothing",
      not job_runs(synthetic_job([{**SCRIPT_STEP, "continue-on-error": True}]), PUBLIC))
check("guard: a job with `continue-on-error: true` counts for nothing",
      not job_runs(synthetic_job([SCRIPT_STEP], **{"continue-on-error": True}), PUBLIC))
check("guard: a job under an `if:` counts for nothing",
      not job_runs(synthetic_job([SCRIPT_STEP], **{"if": "github.ref == 'refs/heads/main'"}), PUBLIC))
check("guard: a job with `if: github.event_name == 'push' || github.event_name == 'pull_request'` counts for nothing (no skipped jobs allowed in ci.yml)",
      not job_runs(ci_model.Job(ROOT / ".github" / "workflows" / "ci.yml", "s",
                                {"runs-on": "ubuntu-latest", "steps": [SCRIPT_STEP],
                                 "if": "github.event_name == 'push' || github.event_name == 'pull_request'"},
                                {"on": {"push": None, "pull_request": None, "schedule": None}}), PUBLIC))
check("guard: lez-harness.sh --shard harness-4 runs public_path; --shard harness-1 does not",
      job_runs(synthetic_job([{"run": "scripts/ci/lez-harness.sh --shard harness-4"}]), PUBLIC)
      and not job_runs(synthetic_job([{"run": "scripts/ci/lez-harness.sh --shard harness-1"}]), PUBLIC))
check("guard: lez-harness.sh --shard harness-4 build / --dry-run runs no test",
      not job_runs(synthetic_job([{"run": "scripts/ci/lez-harness.sh --shard harness-4 build"}]), PUBLIC)
      and not job_runs(synthetic_job([{"run": "scripts/ci/lez-harness.sh --shard harness-4 --dry-run"}]), PUBLIC))
check("guard: lez-harness.sh --shard harness-4 && echo ok || true masks failure",
      not job_runs(synthetic_job([{"run": "scripts/ci/lez-harness.sh --shard harness-4 && echo ok || true"}]), PUBLIC))


def lez_text(text):
    return synthetic_job([{"working-directory": "lez", "run": text}])


check("guard: `cargo test ... || true` masks the test's failure",
      not job_runs(lez_text("RISC0_DEV_MODE=1 cargo test -p harness --locked || true"), PUBLIC))
check("guard: `cargo test ... && echo ok || true` masks it too (the chain before `||`)",
      not job_runs(lez_text("RISC0_DEV_MODE=1 cargo test -p harness --locked && echo ok || true"), PUBLIC))
check("guard: `cargo test ... || exit 1` keeps the failure",
      job_runs(lez_text("RISC0_DEV_MODE=1 cargo test -p harness --locked || exit 1"), PUBLIC))
check("guard: a cargo test run as an `if` condition counts for nothing",
      not job_runs(lez_text("if RISC0_DEV_MODE=1 cargo test -p harness --locked; then echo ok; fi"), PUBLIC))
check("guard: a cargo test run in the background (&) counts for nothing",
      not job_runs(lez_text("RISC0_DEV_MODE=1 cargo test -p harness --locked &\nwait"), PUBLIC))
check("guard: an unconditional `exit 0` before the test",
      not job_runs(lez_text("exit 0\nRISC0_DEV_MODE=1 cargo test -p harness --locked"), PUBLIC))
check("guard: an `exit` inside an `if` block does not stop the trace",
      job_runs(lez_text('if [ -n "$NO_SUCH_VARIABLE" ]; then exit 0; fi\nRISC0_DEV_MODE=1 cargo test -p harness --locked'),
               PUBLIC))
check("guard: an `exit` inside a function body does not stop the trace",
      job_runs(lez_text("die() {\n  exit 1\n}\nRISC0_DEV_MODE=1 cargo test -p harness --locked"), PUBLIC))
check("cargo: `-- --skip P` where P is in a test's path leaves the file out",
      not ci_model.cargo_runs(C(LEZ_CMD + ["--", "--skip", "a"], "lez", {}, "t"), PUBLIC)[0])
check("cargo: `-- --skip P` matching none of the file's tests keeps it",
      ci_model.cargo_runs(C(LEZ_CMD + ["--", "--skip", "zz_no_such_test"], "lez", {}, "t"), PUBLIC)[0])
check("cargo: a file that asserts RISC0_DEV_MODE (attest_private.rs) needs the command to set it",
      not ci_model.cargo_runs(C(LEZ_CMD, "lez", {}, "t"), "lez/harness/tests/attest_private.rs")[0]
      and ci_model.cargo_runs(C(LEZ_CMD, "lez", {"RISC0_DEV_MODE": "1"}, "t"), "lez/harness/tests/attest_private.rs")[0])
MODULE_GATED = '#[cfg(feature = "x")]\nmod t {\n    #[test]\n    fn a() {}\n}\n'
TEST_GATED = '#[cfg(feature = "x")]\n#[test]\nfn a() {}\n'
check("features: cargo_runs refuses a file whose every test is in a gated module",
      not ci_model.cargo_runs(C(LEZ_CMD, "lez", {}, "t"), PUBLIC, text=MODULE_GATED)[0])
check("features: cargo_runs refuses a file whose every test is gated",
      not ci_model.cargo_runs(C(LEZ_CMD, "lez", {}, "t"), PUBLIC, text=TEST_GATED)[0])
check("features: ... and accepts it once the command enables the feature",
      ci_model.cargo_runs(C(LEZ_CMD + ["--features", "x"], "lez", {}, "t"), PUBLIC, text=TEST_GATED)[0])
IGNORED = "#[test]\n#[ignore]\nfn a() {}\n"
check("cargo: a file whose every test is #[ignore]d is not run",
      not ci_model.cargo_runs(C(LEZ_CMD, "lez", {}, "t"), PUBLIC, text=IGNORED)[0])
check("cargo: ... unless the harness is given --ignored",
      ci_model.cargo_runs(C(LEZ_CMD + ["--", "--ignored"], "lez", {}, "t"), PUBLIC, text=IGNORED)[0])
check("guard: `cargo test ... | tee log` in a default-shell step (bash -e, no pipefail) counts for nothing",
      not job_runs(lez_text("RISC0_DEV_MODE=1 cargo test -p harness --locked | tee log"), PUBLIC))
check("guard: ... with `shell: bash` (pipefail) it counts",
      job_runs(synthetic_job([{"working-directory": "lez", "shell": "bash",
                               "run": "RISC0_DEV_MODE=1 cargo test -p harness --locked | tee log"}]), PUBLIC))
check("guard: ... and with `set -o pipefail` first",
      job_runs(lez_text("set -o pipefail\nRISC0_DEV_MODE=1 cargo test -p harness --locked | tee log"), PUBLIC))
check("guard: a custom shell without -e: a test that is not the last command counts for nothing",
      not job_runs(synthetic_job([{"working-directory": "lez", "shell": "bash {0}",
                                   "run": "RISC0_DEV_MODE=1 cargo test -p harness --locked\necho done"}]), PUBLIC))
check("guard: ... and counts once the text sets -e",
      job_runs(synthetic_job([{"working-directory": "lez", "shell": "bash {0}",
                               "run": "set -e\nRISC0_DEV_MODE=1 cargo test -p harness --locked\necho done"}]), PUBLIC))
LH = jobs["lez-harness"]
last = LH.steps[-1] if LH.steps else {}
check("jobs: no job in ci.yml has a job-level if: but the path filter, true on every push to main (none skipped there)",
      all(n in FILTERED for n, j in jobs.items() if j.workflow.name == "ci.yml" and n in RAW_IF)
      and all("if" not in j.spec for j in jobs.values() if j.workflow.name == "ci.yml"))


def _eval_gha_expr(value, ctx):
    """Evaluate a small GitHub Actions expression subset (==, !=, &&, ||, format(), github.*)."""
    if not isinstance(value, str):
        return value

    def eval_atom(tok):
        tok = tok.strip()
        if tok == "true":
            return True
        if tok == "false":
            return False
        if len(tok) >= 2 and tok[0] == "'" and tok[-1] == "'":
            return tok[1:-1].replace("''", "'")
        m_fmt = re.fullmatch(r"format\(\s*'((?:''|[^'])*)'\s*,\s*(.+)\)", tok)
        if m_fmt:
            fmt = m_fmt.group(1).replace("''", "'")
            args = [eval_atom(a) for a in m_fmt.group(2).split(",")]
            return fmt.format(*args)
        if tok in ctx:
            return ctx[tok]
        raise AssertionError(f"unsupported expression token in concurrency test: {tok!r}")

    def eval_cmp(expr):
        for op in ("==", "!="):
            if op in expr:
                lhs, rhs = expr.split(op, 1)
                lv, rv = eval_atom(lhs), eval_atom(rhs)
                return (lv == rv) if op == "==" else (lv != rv)
        return eval_atom(expr)

    def eval_and(expr):
        res = True
        for part in expr.split("&&"):
            res = eval_cmp(part)
            if not res:
                return res
        return res

    def eval_or(expr):
        res = False
        for part in expr.split("||"):
            res = eval_and(part)
            if res:
                return res
        return res

    m_whole = re.fullmatch(r"\$\{\{(.*)\}\}", value.strip())
    if m_whole:
        return eval_or(m_whole.group(1))
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(eval_or(m.group(1))), value)


ci_doc = ci_model.load_yaml((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
ci_conc = ci_doc.get("concurrency") or {}
m1_ctx = {"github.ref": "refs/heads/main", "github.run_id": "1001", "github.sha": "aaaa"}
m2_ctx = {"github.ref": "refs/heads/main", "github.run_id": "1002", "github.sha": "bbbb"}
b1_ctx = {"github.ref": "refs/heads/feat", "github.run_id": "2001", "github.sha": "cccc"}
b2_ctx = {"github.ref": "refs/heads/feat", "github.run_id": "2002", "github.sha": "dddd"}
pr1_ctx = {"github.ref": "refs/pull/42/merge", "github.run_id": "3001", "github.sha": "eeee"}
pr2_ctx = {"github.ref": "refs/pull/42/merge", "github.run_id": "3002", "github.sha": "ffff"}
g_m1, g_m2 = _eval_gha_expr(ci_conc.get("group"), m1_ctx), _eval_gha_expr(ci_conc.get("group"), m2_ctx)
g_b1, g_b2 = _eval_gha_expr(ci_conc.get("group"), b1_ctx), _eval_gha_expr(ci_conc.get("group"), b2_ctx)
g_p1, g_p2 = _eval_gha_expr(ci_conc.get("group"), pr1_ctx), _eval_gha_expr(ci_conc.get("group"), pr2_ctx)
cip_m = _eval_gha_expr(ci_conc.get("cancel-in-progress"), m1_ctx)
cip_b = _eval_gha_expr(ci_conc.get("cancel-in-progress"), b1_ctx)
cip_p = _eval_gha_expr(ci_conc.get("cancel-in-progress"), pr1_ctx)
check("jobs: ci.yml concurrency isolates each run on main (unique group, cancel-in-progress false) and cancels superseded runs elsewhere",
      bool(g_m1) and bool(g_m2) and g_m1 != g_m2 and cip_m is False
      and bool(g_b1) and g_b1 == g_b2 and cip_b is True
      and bool(g_p1) and g_p1 == g_p2 and g_p1 != g_b1 and cip_p is True)
check("jobs: lez-harness is a matrix job (its one condition the path filter) running scripts/ci/lez-harness.sh --shard \"$SHARD\" via env",
      last.get("run") == 'scripts/ci/lez-harness.sh --shard "$SHARD"'
      and (last.get("env") or {}).get("SHARD") == "${{ matrix.shard }}"
      and "if" not in last and "continue-on-error" not in last
      and "if" not in LH.spec and "continue-on-error" not in LH.spec and LH.on_change
      and ci_model.step_guard(LH, last) is None
      and bool(((LH.spec.get("strategy") or {}).get("matrix") or {}).get("shard")))
LHF = jobs["lez-harness-full"]
lhf_last = LHF.steps[-1] if LHF.steps else {}
check("jobs: lez-harness-full runs unsharded in lez-full.yml on schedule and workflow_dispatch with no if:",
      LHF.workflow.name == "lez-full.yml"
      and lhf_last.get("run") == "scripts/ci/lez-harness.sh"
      and "if" not in LHF.spec and "if" not in lhf_last and "continue-on-error" not in lhf_last
      and not LHF.on_change
      and "schedule" in LHF.triggers and "workflow_dispatch" in LHF.triggers
      and ci_model.step_guard(LHF, lhf_last) is None)

# ── The justfile runs the CI jobs' commands (docs/cli-coverage.md, G17) ─────────────────────────────
# `just` itself need not be installed (and is not, on the machine that wrote this): the justfile is parsed
# here, and each job recipe's commands are compared with the job's `run:` steps as run_steps reads them
# from the workflows, so a recipe cannot drift from its job: not the command text, nor the directory it runs
# in, the environment the workflow sets for it, or the shell options it runs under (a command added, dropped,
# a step's working-directory, a step environment, a shell without pipefail — review round 3, M5).


def justfile_parts(text):
    """The justfile read as just reads it, as far as these recipes need: its assignments (name -> text, the
    exported names apart), its `set shell` line, and its recipes (name -> params and command lines, `@` and
    shell comments out)."""
    assigns, exports, recipes, set_shell, current = {}, set(), {}, "", None
    for line in text.split("\n"):
        if not line.strip():
            continue
        if line[0] in " \t":  # a recipe's body
            if current is None:
                raise AssertionError(f"justfile: an indented line outside any recipe: {line!r}")
            body = line.strip()
            if body.startswith("#"):  # passed to the shell, which takes it for a comment
                continue
            if body.startswith("@"):  # just's "quiet" marker, not part of the command
                body = body[1:].lstrip()
            current["lines"].append(body)
            continue
        if current is not None:
            recipes[current["name"]] = current
            current = None
        if line.startswith("#") or line.startswith("set "):
            if line.startswith("set shell"):
                set_shell = line.partition("set shell")[2].partition(":=")[2].strip()
            continue
        if ":=" in line:  # an assignment (`set shell := …` was caught above)
            lhs, _, value = line.partition(":=")
            lhs = lhs.strip()
            if lhs.startswith("export "):
                lhs = lhs[len("export "):].strip()
                exports.add(lhs)
            assigns[lhs] = value.strip()
            continue
        if line.endswith(":"):  # a recipe header
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)(.*)$", line[:-1].strip())
            if not m:
                raise AssertionError(f"justfile: an unparsable recipe header: {line!r}")
            current = {"name": m.group(1), "params": (m.group(2) or "").split(), "lines": []}
            continue
        raise AssertionError(f"justfile: an unparsable line: {line!r}")
    if current is not None:
        recipes[current["name"]] = current
    return assigns, exports, recipes, set_shell


assigns, exports, recipes, set_shell = justfile_parts((ROOT / "justfile").read_text(encoding="utf-8"))
check("justfile: every recipe of the file is parsed (update this list when a recipe is added)",
      set(recipes) == {"default", "bench", "bench-user", "m0", "release", "release-verify", "deploy-testnet",
                       "halmos-long", "verify", "lez-read", "ci-commands", "idl", "admin", "links",
                       "ci-verify", "lez-harness", "security-review"})
check("justfile: RUNNER_TEMP is exported with a local default (the links job's record check writes there)",
      "RUNNER_TEMP" in exports and "env_var_or_default" in assigns.get("RUNNER_TEMP", ""))
check("justfile: FOUNDRY_OFFLINE is exported as the workflows set it for the whole file (ci.yml's env)",
      "FOUNDRY_OFFLINE" in exports and assigns.get("FOUNDRY_OFFLINE", "").strip("\"'") == "false")
# The shell every recipe line runs under: the file's `set shell := ["bash", "-euo", "pipefail", "-c"]`.
shell_words = re.findall(r'"([^"]*)"', set_shell)
JUST_ERREXIT = any(re.fullmatch(r"-[a-z]*e[a-z]*", w) for w in shell_words[1:])
JUST_PIPEFAIL = "pipefail" in shell_words
check("justfile: every recipe line runs under bash with errexit and pipefail (the file's `set shell`)",
      shell_words[:1] == ["bash"] and shell_words[-1] == "-c" and JUST_ERREXIT and JUST_PIPEFAIL)

# What a recipe line and a CI step's command line each run with, beyond the text: the directory, the
# environment set for it, and the shell options. GitHub's runner provides GITHUB_WORKSPACE and RUNNER_TEMP to
# every step, and the justfile exports RUNNER_TEMP as its local stand-in. Ignore only those implicit defaults:
# an explicit workflow/job/step override belongs to that job and must be compared like any other environment.
RUNNER_PROVIDES = {"GITHUB_WORKSPACE", "RUNNER_TEMP"}


def job_entries(job):
    """The job's `run:` commands as a recipe must run them: one entry per command line, each with its own
    step's directory, environment and shell options, as ci_model.run_steps reads them from the workflow."""
    out = []
    for step in ci_model.run_steps(job):
        explicit = set(job.env) | set(job.steps[step["step"] - 1].get("env") or {})
        env = {k: v for k, v in step["env"].items() if k not in RUNNER_PROVIDES or k in explicit}
        for line in step["text"].splitlines():
            if line.strip():
                out.append({"text": line.strip(), "cwd": step["cwd"], "env": dict(env),
                            "errexit": step["errexit"], "pipefail": step["pipefail"]})
    return out


def just_entries(lines):
    """A recipe's lines as `just` runs them: from the repository root, with the justfile's own exported
    variables, under the file's `set shell` options."""
    env = {n: assigns[n].strip().strip("\"'") for n in exports if n not in RUNNER_PROVIDES}
    return [{"text": line, "cwd": ".", "env": dict(env), "errexit": JUST_ERREXIT, "pipefail": JUST_PIPEFAIL}
            for line in lines]


def entry_drift(want, got):
    """Where two lists of execution entries differ, each difference named: the command itself, the directory
    it runs in, the environment set for it, or the shell options (errexit, pipefail). Empty means no drift."""
    out = []
    for i in range(max(len(want), len(got))):
        w = want[i] if i < len(want) else None
        g = got[i] if i < len(got) else None
        if w is None or g is None:
            out.append(f"entry {i}: {'the job runs it' if w else 'only the recipe does'}: "
                       f"{(w or g)['text']!r}")
        elif w["text"] != g["text"]:
            out.append(f"entry {i}: the job runs {w['text']!r}, the recipe {g['text']!r}")
        else:
            if w["cwd"] != g["cwd"]:
                out.append(f"entry {i} ({w['text']!r}): the job runs it in {w['cwd']!r}, the recipe in {g['cwd']!r}")
            if w["env"] != g["env"]:
                out.append(f"entry {i} ({w['text']!r}): the job's environment {w['env']} != the recipe's {g['env']}")
            if (w["errexit"], w["pipefail"]) != (g["errexit"], g["pipefail"]):
                out.append(f"entry {i} ({w['text']!r}): the job's shell (errexit {w['errexit']}, pipefail "
                           f"{w['pipefail']}) != the recipe's (errexit {g['errexit']}, pipefail {g['pipefail']})")
    return out


def recipe_drift(job, recipe):
    """The drift between a recipe that runs a whole CI job and the job itself: the command text, the
    directory each line runs in, the environment set for it, and the shell options. None (no recipe) is its
    own drift. This is the one comparison the four whole-job recipes are held to, and the one the drift tests
    below plant counter-examples into, so a weaker comparison cannot pass both."""
    if recipe is None:
        return ["no such recipe"]
    return entry_drift(job_entries(job), just_entries(recipe["lines"]))


# The recipe that runs a whole CI job, and the job it runs (`ci-verify` because `verify` passes ARGS through
# to scripts/verify.py itself). Each recipe line is one command line of the job, in order, with the step's
# directory, environment and shell; `uses:` steps are the runner's setup and no recipe's business.
for recipe_name, job_name in (("idl", "idl"), ("admin", "admin"), ("links", "links"), ("ci-verify", "verify")):
    job = jobs.get(job_name)
    check(f"justfile: the recipe {recipe_name} names a job the workflows define", job is not None)
    if job is None:
        continue
    check(f"justfile: the recipe {recipe_name} takes no argument (the job's commands are fixed)",
          recipe_name in recipes and not recipes[recipe_name]["params"])
    drift = recipe_drift(job, recipes.get(recipe_name))
    check(f"justfile: the recipe {recipe_name} runs the {job_name} job's commands as the job does: the text, "
          f"the directory, the environment and the shell options", not drift)
    for d in drift[:4]:
        print(f"     {d}")

# The drift the recipe comparison must refuse, each planted in a workflow of its own (review round 3, M5):
# a step's working-directory, a step's environment, and a default-shell pipeline — GitHub's default step shell
# is `bash -e` without pipefail, so `false | true` succeeds there while the recipe's bash -euo pipefail
# aborts on it; a recipe may not silently run commands under different semantics than its job.


def job_of(text):
    doc = ci_model.load_yaml(text)
    name, spec = next(iter(doc["jobs"].items()))
    return ci_model.Job(pathlib.Path("drift.yml"), name, spec, doc)


def recipe_of(*lines):
    return {"name": "j", "params": [], "lines": list(lines)}


DRIFT_WORKFLOW = """\
name: drift
on: push
env:
  FOUNDRY_OFFLINE: "false"
jobs:
  j:
    runs-on: ubuntu-latest
    defaults:
      run:
        shell: bash
    steps:
      - run: make check
"""
check("recipes: the same command, directory, environment and shell options is no drift",
      recipe_drift(job_of(DRIFT_WORKFLOW), recipe_of("make check")) == [])
other_dir = recipe_drift(job_of(DRIFT_WORKFLOW.replace(
    "      - run: make check", "      - run: make check\n        working-directory: vault")), recipe_of("make check"))
check("recipes: a step's working directory the recipe does not run in is drift",
      len(other_dir) == 1 and "the job runs it in 'vault'" in other_dir[0])
other_env = recipe_drift(job_of(DRIFT_WORKFLOW.replace(
    "      - run: make check", "      - run: make check\n        env:\n          FOO: bar")), recipe_of("make check"))
check("recipes: a step's environment the recipe does not set is drift",
      len(other_env) == 1 and "the job's environment" in other_env[0] and "'FOO': 'bar'" in other_env[0])
for reserved_name, reserved_value in (("RUNNER_TEMP", "/chosen/runner-temp"),
                                      ("GITHUB_WORKSPACE", "/chosen/workspace")):
    reserved_env = recipe_drift(job_of(DRIFT_WORKFLOW.replace(
        "      - run: make check",
        f"      - run: make check\n        env:\n          {reserved_name}: {reserved_value}")), recipe_of("make check"))
    check(f"recipes: an explicit step {reserved_name} override the recipe does not set is drift",
          len(reserved_env) == 1 and "the job's environment" in reserved_env[0]
          and f"'{reserved_name}': '{reserved_value}'" in reserved_env[0])
pipeline = recipe_drift(job_of(DRIFT_WORKFLOW.replace(
    "    defaults:\n      run:\n        shell: bash\n", "").replace("make check", "false | true")),
    recipe_of("false | true"))
check("recipes: a default-shell pipeline (false | true) is drift, and the drift names pipefail",
      len(pipeline) == 1 and "pipefail" in pipeline[0])
just_side = recipe_drift(job_of(DRIFT_WORKFLOW), recipe_of("make check", "make again"))
check("recipes: a command the recipe adds beyond the job's is drift",
      len(just_side) == 1 and "only the recipe does" in just_side[0])
check("recipes: a job the recipe does not name is drift",
      recipe_drift(job_of(DRIFT_WORKFLOW), None) == ["no such recipe"])
# `just lez-harness SHARD`: the job's test step, with the recipe's argument for the matrix value. The steps
# before it are the runner's setup (toolchains, upstream sources, libraries) and the job's own build step.
LH_STEPS = {}
for step in ci_model.run_steps(jobs["lez-harness"]):
    LH_STEPS.setdefault(repr(step["combo"]), []).append(step)
check("justfile: the recipe lez-harness takes the shard as its one argument",
      "lez-harness" in recipes and recipes["lez-harness"]["params"] == ["shard"])
for combo, steps in LH_STEPS.items():
    shard = steps[0]["combo"]["shard"]
    last = steps[-1]  # the step that runs the shard's tests (the one after the build step)
    want = last["text"].replace('"$SHARD"', shard)
    got = (recipes.get("lez-harness", {}).get("lines") or [""])[0].replace('"$1"', shard)
    check(f"justfile: the recipe lez-harness runs the job's test step of shard {shard}",
          got == want and last["text"].endswith('lez-harness.sh --shard "$SHARD"'))

# ── check-row-tests.py refuses false claims ────────────────────────────────────────────────────────
checker = HERE / "check-row-tests.py"
real = (HERE / "row-tests.toml").read_text(encoding="utf-8")


def run_checker(text, *args, traceability=None):
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "row-tests.toml"
        path.write_text(text, encoding="utf-8")
        extra = []
        if traceability is not None:
            (pathlib.Path(d) / "traceability.md").write_text(traceability, encoding="utf-8")
            extra = ["--traceability", str(pathlib.Path(d) / "traceability.md")]
        p = subprocess.run([sys.executable, "-I", str(checker), "--map", str(path), *extra, *args],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


rc, out = run_checker(real)
check("checker: the real map is consistent (exit 0)", rc == 0)
claim = '{ path = "vault/test/Refund.t.sol", kind = "test", ci = "vault" }'
if claim in real:
    rc, out = run_checker(real.replace(claim, '{ path = "vault/test/Refund.t.sol", kind = "test", ci = "test" }', 1))
    check("checker: a Foundry test claimed for the Rust job is refused", rc == 1 and "job test does not run it" in out)
    rc, out = run_checker(real.replace(claim, '{ path = "vault/test/Refund.t.sol", kind = "record" }', 1))
    check("checker: a test file listed as a record is refused", rc == 1 and "a test file listed as a record" in out)
else:
    check("checker: the map still names vault/test/Refund.t.sol for the vault job", False)
rc, out = run_checker(real.replace('kind = "document"', 'kind = "doc"', 1))
check("checker: an unknown kind is refused", rc == 1 and "is none of test, record, document" in out)

# ── R.11's numbers and gate: what counts as a test CI runs ──────────────────────────────────────────
# The real map's counts, as docs/EVIDENCE.md row 162 states them: update these lines with the map (a row that gains a
# test CI runs moves both numbers).
rc, out = run_checker(real, "--list")
check("checker: the real map, RFP-022: 67 of 68 hard rows with a test CI runs",
      "RFP-022: 68 hard rows; 67 with a test CI runs; 1 without one" in out)
check("checker: the real map, RFP-021: 56 of 59 hard rows with a test CI runs",
      "RFP-021: 59 hard rows; 56 with a test CI runs; 3 without one" in out)
listed = re.findall(r"^    (RFP-02[12] (?:VS|Sec|Priv|F|U|R|P|S)\.\d+): (\S+)$", out, re.M)
rows022 = [rid for rid, _ in listed if rid.startswith("RFP-022 ")]
check("checker: --list gives every hard row its status", len(listed) == 59 + 68 and len(rows022) == 68)
rc, out = run_checker(real, "--require-ci", "RFP-022")
check("checker: --require-ci RFP-022 exits 1 on the real map and counts the rows without a test CI runs",
      rc == 1 and "--require-ci RFP-022: 1 hard row(s) without a test CI runs" in out)

# Synthetic maps: the real one with a test the vault job runs added to some RFP-022 rows (a row may have
# several [[row]] blocks; the checker joins them).
IN_CI = '{ path = "vault/test/Refund.t.sol", kind = "test", ci = "vault" }'
IN_MANUAL_JOB = '{ path = "scripts/ci/lez-harness.sh", kind = "test", ci = "lez-harness-full" }'


def with_tests(text, ids, test=IN_CI):
    return text + "".join(f'\n[[row]]\nid = "{rid}"\ntests = [ {test} ]\n' for rid in ids)


rc, out = run_checker(with_tests(real, rows022), "--require-ci", "RFP-022")
check("checker: --require-ci RFP-022 exits 0 once every RFP-022 row has a test CI runs",
      rc == 0 and "RFP-022: 68 hard rows; 68 with a test CI runs; 0 without one" in out
      and "--require-ci RFP-022: every hard row has a test CI runs" in out)
# S.1 has a test on the build box only in the real map (lez/testnet04/day1.sh sends to a public LEZ testnet)
others = [rid for rid in rows022 if rid != "RFP-022 S.1"]
rc, out = run_checker(with_tests(real, others), "--require-ci", "RFP-022")
check("checker: a row whose tests run on the box only is not counted as CI, and the gate names it",
      rc == 1 and "RFP-022: 68 hard rows; 67 with a test CI runs; 1 without one" in out
      and "tests run on the build box or by hand only (1): S.1" in out
      and "--require-ci RFP-022: 1 hard row(s) without a test CI runs" in out)
rc, out = run_checker(with_tests(with_tests(real, others), ["RFP-022 S.1"], IN_MANUAL_JOB), "--require-ci", "RFP-022")
check("checker: a test in a job started by hand only is counted as manual, not as CI",
      rc == 1 and "RFP-022: 68 hard rows; 67 with a test CI runs; 1 without one" in out
      and "a test in a workflow started by hand only (1): S.1" in out)
IN_FULL_JOB = '{ path = "lez/harness/tests/public_path.rs", kind = "test", ci = "lez-harness-full" }'
rc, out = run_checker(with_tests(with_tests(real, others), ["RFP-022 S.1"], IN_FULL_JOB), "--require-ci", "RFP-022")
check("checker: a test in lez-full.yml (lez-harness-full) is counted as manual, not as CI",
      rc == 1 and "RFP-022: 68 hard rows; 67 with a test CI runs; 1 without one" in out
      and "a test in a workflow started by hand only (1): S.1" in out)
# The matrices must hold 59 and 68 hard rows: one RFP-022 row taken out of a copy of traceability.md.
lines, rfp, dropped = [], None, False
for line in (ROOT / "docs" / "traceability.md").read_text(encoding="utf-8").splitlines(keepends=True):
    if line.startswith("## "):
        rfp = line[3:10]
    if rfp == "RFP-022" and not dropped and re.match(r"^\|\s*F\.4\s*\|", line):
        dropped = True
        continue
    lines.append(line)
rc, out = run_checker(real, traceability="".join(lines))
check("checker: a matrix holding 67 hard rows for RFP-022 is refused",
      dropped and rc == 1 and "traceability.md holds 67 hard rows for RFP-022, expected 68" in out)

# ── The path filter of ci.yml's heavy jobs, and the compile cache ───────────────────────────────────
all_jobs = ci_model.jobs()
ci_jobs = {n: j for n, j in all_jobs.items() if j.workflow.name == "ci.yml"}
HEAVY = {"lez-harness", "lez-040", "lez-040-privacy", "lez-040-guests", "names", "msg", "roundtrip"}
filtered = {n for n in ci_jobs if crt.main_push_filter(ci_jobs, n)}
check("filter: exactly the heavy jobs run under the path filter, each on its output `heavy`",
      filtered == HEAVY and all(crt.main_push_filter(ci_jobs, n) == "heavy" for n in HEAVY))
check("filter: every other job of ci.yml runs on every push and pull request (no `if:`, no `needs:`)",
      all("if" not in j.spec and "needs" not in j.spec for n, j in ci_jobs.items() if n not in HEAVY))
check("filter: verify, links and the light jobs are not among the filtered",
      not filtered & {"verify", "links", "test", "vault", "deps", "monitor", "witness-independence", "modules-resolve"})
gate = ci_jobs["changes"]
all_step = [s for s in gate.steps if s.get("id") == "all"]
check("filter: the job `changes` writes run=true on a push to main, of a tag and on a manual run, without a condition",
      len(all_step) == 1 and all_step[0]["run"].strip() == crt.FILTER_ALL_RUN and "if" not in all_step[0]
      and "github.ref == 'refs/heads/main'" in crt.FILTER_ALL_RUN and "github.event_name == 'workflow_dispatch'"
      in crt.FILTER_ALL_RUN and not any(k in gate.spec for k in ("if", "needs", "continue-on-error")))
check("filter: ci.yml still runs on every push, pull request and manual dispatch",
      gate.triggers == ["pull_request", "push", "workflow_dispatch"])
filter_step = [s for s in gate.steps if s.get("id") == "filter"]
check("filter: dorny/paths-filter pinned by commit, by git (no token), against the merge-base (no `base`)",
      len(filter_step) == 1 and re.fullmatch(r"dorny/paths-filter@[0-9a-f]{40}", filter_step[0]["uses"]) is not None
      and filter_step[0]["with"].get("token") == "" and "base" not in filter_step[0]["with"]
      and filter_step[0]["with"].get("predicate-quantifier") == "some-with-excludes"
      and filter_step[0].get("if") == "steps.all.outputs.run != 'true'")
patterns = ci_model.load_yaml(filter_step[0]["with"]["filters"])["heavy"] if filter_step else []
UNREAD = ["docs/requirements-status.md", "site/**", "scripts/verifylib/**", "scripts/test_verify*.py"]
check("filter: every path but the unread list runs the heavy jobs (`**` and the dot paths, then only exclusions)",
      patterns[:3] == ["**", ".*", ".*/**"] and patterns[3:] == ["!" + u for u in UNREAD])


def _unread_literal(u):
    """The fixed start of a pattern: `site/**` -> `site/`, `scripts/test_verify*.py` -> `scripts/test_verify`."""
    return u.split("*", 1)[0] if "*" in u else u


# What a heavy job may read: the code it builds or runs. Not: the documents and Markdown, the build page's sources,
# run records and results, the built site bundle, verify.py and its checks and tests, the other checkers and the tests
# the light jobs run (links, vault: scripts/test_*.py, scripts/check-*.py, deploy/testnet/tests/), the justfile (no job
# runs it), the workflows (their jobs' steps are traced below), and this test and the row map; and four tools no heavy
# job runs, each run by the light jobs' tests: scripts/lez-read.py (test_lez040_decode.py; it imports verifylib),
# scripts/site-manifest.py (verify's site checks), deploy/testnet/site-delta.py (test_site_delta.py) and the wallet's
# local server deploy/testnet/web/wallet/test/serve.py (test_serve_site.py; the msg job's node tests do not start it).
NOT_HEAVY_CODE = [":!docs", ":!*.md", ":!site", ":!e2e/runs", ":!**/results/**", ":!bench/report",
                  ":!deploy/testnet/web/build", ":!deploy/testnet/tests", ":!scripts/verifylib", ":!scripts/verify*",
                  ":!scripts/lez-read.py", ":!scripts/site-manifest.py", ":!deploy/testnet/site-delta.py",
                  ":!deploy/testnet/web/wallet/test/serve.py",
                  ":!scripts/test_*.py", ":!scripts/check-*.py", ":!scripts/ci/check-row-tests.py",
                  ":!scripts/ci/check-portable.py", ":!scripts/ci/check-actions-pinned.py", ":!scripts/ci/pin-actions.py",
                  ":!scripts/ci/test_*.py", ":!scripts/ci/row-tests.toml", ":!justfile", ":!.github", ":!*.json",
                  ":!*.txt", ":!*.log", ":!*.tsv", ":!*.jsonl"]
for u in UNREAD:
    lit = _unread_literal(u)
    out = subprocess.run(["git", "grep", "-n", "-I", "-E", r"(^|[^A-Za-z0-9_.-])" + re.escape(lit), "--", ".",
                          f":!{lit.rstrip('/')}", *NOT_HEAVY_CODE], cwd=ROOT, capture_output=True, text=True).stdout
    code = [ln for ln in out.splitlines()
            if not ln.split(":", 2)[-1].lstrip().startswith(("#", "//", "/*", "*", "--", ";", "<!--", "\""""))]
    if u == "scripts/verifylib/**":  # Python reaches it by module name too
        out = subprocess.run(["git", "grep", "-n", "-I", "-E", r"^\s*(from|import) verifylib", "--", ".", *NOT_HEAVY_CODE],
                             cwd=ROOT, capture_output=True, text=True).stdout
        code += out.splitlines()
    check(f"filter: no code a heavy job builds or runs names {lit} (outside comments)", not code)
    if code:
        print("\n".join("     " + ln[:160] for ln in code[:5]))
tracked = ci_model.tracked_paths()
for n in sorted(HEAVY):
    cmds = ci_model.trace(ci_jobs[n], tracked)
    bad = [c for c in cmds if (c.cwd or ".") != "." and any(fnmatch_unread(c.cwd) for fnmatch_unread in
                                                            [lambda d: any(d == _unread_literal(u) or d.startswith(_unread_literal(u) + "/") for u in UNREAD)])]
    bad += [c for c in cmds if any(ci_model.invokes(c, p, tracked) for p in tracked
                                   if any(p == _unread_literal(u) or p.startswith(_unread_literal(u).rstrip("/") + "/")
                                          for u in UNREAD if not u.endswith(".py"))) ]
    check(f"filter: job {n} runs nothing in, and no script of, the unread list", cmds and not bad)

# main_push_filter refuses any other form: a synthetic workflow with the real `changes` job and one filtered job.
wf_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
gate_block = wf_text.split("\n  changes:\n", 1)[1].split("\n  test:\n", 1)[0]


def filter_case(job_if, gate_edit=None, needs="changes"):
    block = gate_block if gate_edit is None else gate_edit(gate_block)
    text = ("name: x\non:\n  push:\njobs:\n  changes:\n" + block + "\n  heavy:\n    needs: " + needs
            + "\n    if: " + job_if + "\n    runs-on: ubuntu-latest\n    steps:\n      - run: cargo test\n")
    doc = ci_model.load_yaml(text)
    path = ROOT / ".github" / "workflows" / "ci.yml"
    jobs_ = {k: ci_model.Job(path, k, v, doc) for k, v in doc["jobs"].items()}
    return crt.main_push_filter(jobs_, "heavy")


check("filter: the real form is the filter", filter_case("needs.changes.outputs.heavy == 'true'") == "heavy")
check("filter: a condition beside it is a condition", filter_case("needs.changes.outputs.heavy == 'true' && false") is None)
check("filter: an output the job does not set is a condition", filter_case("needs.changes.outputs.other == 'true'") is None)
check("filter: needing another job too is a condition",
      filter_case("needs.changes.outputs.heavy == 'true'", needs="[changes, test]") is None)
check("filter: a `changes` whose step all does not hold on main is a condition",
      filter_case("needs.changes.outputs.heavy == 'true'",
                  lambda b: b.replace("github.ref == 'refs/heads/main' || ", "", 1)) is None)
check("filter: a `changes` under a condition of its own is a condition",
      filter_case("needs.changes.outputs.heavy == 'true'",
                  lambda b: b.replace("    runs-on: ubuntu-latest\n", "    if: false\n    runs-on: ubuntu-latest\n", 1)) is None)
check("filter: an output read from the filter alone is a condition",
      filter_case("needs.changes.outputs.heavy == 'true'",
                  lambda b: b.replace("steps.all.outputs.run == 'true' || ", "", 1)) is None)

# The desktop runners (scripts/ci/desktop.sh; ci.yml's and sequencer.yml's headers). Exactly these jobs may run there,
# each with the one condition: the variable FERRATA_DESKTOP_RUNNERS is 1, the owner's repository, a push, a scheduled or
# a manual run (never a pull request), and not a manual run with `hosted` set; otherwise GitHub's runner.
DESKTOP_COND = ("vars.FERRATA_DESKTOP_RUNNERS == '1' && github.repository_owner == 'rainbowpuffpuff' && github.actor == github.repository_owner && "
                "contains(fromJSON('[\"push\",\"workflow_dispatch\",\"schedule\"]'), github.event_name) && !inputs.hosted")
DESKTOP_RUNS_ON = ("${{ " + DESKTOP_COND + " && fromJSON('[\"self-hosted\",\"Linux\",\"X64\",\"pc\"]') || 'ubuntu-latest' }}")
DESKTOP_CACHE = "${{ !(" + DESKTOP_COND + ") && 'sccache' || '' }}"
DESKTOP_JOBS = {("ci.yml", "roundtrip"), ("sequencer.yml", "sequencer-attest"), ("sequencer.yml", "sequencer-roundtrip"),
                ("sequencer.yml", "sequencer-attest-v040"), ("sequencer.yml", "sequencer-zone-v040"),
                ("sequencer.yml", "sequencer-roundtrip-v040")}
HOSTED_IF, DESKTOP_IF = "runner.environment == 'github-hosted'", "runner.environment == 'self-hosted'"
# The commands that start servers on fixed loopback ports (a sequencer on 3040, a node on 18080, anvil on 18545-18547):
# e2e/ci/run.sh but its build stage, the tool's end-to-end test, the sequencer scripts' run stage, the zone's runs, the
# v0.4.0 round trip's run stage; from the root or a directory below it.
_SERVER = (r"(?:\.\./)*(?:\./)?(?:e2e/ci/run\.sh(?:\s*$|\s+(?!build\b)\S)|cli/tests/e2e\.sh\b"
           r"|scripts/ci/sequencer-(?:attest|roundtrip)\.sh \S+ run\b|attestor/zone-v040\.sh (?:standalone|vote)\b"
           r"|cli/v040/ci-roundtrip\.sh run\b)")
SERVER_ANYWHERE = re.compile(r"(?:^|[\s;&|(])" + _SERVER, re.M)
_ASSIGNS = r"(?:[A-Z_][A-Z0-9_]*=\S+ )*"
ISOLATED_SERVER = re.compile(_ASSIGNS + r"(?:\.\./)*scripts/ci/desktop\.sh isolate " + _ASSIGNS + _SERVER + r"[^;&|`\n]*")
HOSTED_LABEL = re.compile(r"(?:ubuntu|macos|windows)-[a-z0-9.]+")
CACHE_ACTIONS = ("actions/cache@", "actions/cache/restore@", "Swatinem/rust-cache@", "mozilla-actions/sccache-action@")


def desktop_set_problems(jobs_: dict) -> list:
    """Every job either runs on one of GitHub's images by name or is one of DESKTOP_JOBS with the one condition."""
    out = []
    for n, j in jobs_.items():
        runs_on, key = j.spec.get("runs-on"), (j.workflow.name, n)
        if isinstance(runs_on, str) and HOSTED_LABEL.fullmatch(runs_on):
            if key in DESKTOP_JOBS:
                out.append(f"{key}: on GitHub's runners only")
        elif key not in DESKTOP_JOBS:
            out.append(f"{key}: runs-on {runs_on!r} is neither one of GitHub's images nor the desktop condition")
        elif str(runs_on) != DESKTOP_RUNS_ON:
            out.append(f"{key}: runs-on is not the one desktop condition")
    return out


def desktop_job_problems(n: str, spec: dict) -> list:
    """A desktop job's steps: the checkout keeping its files there, then desktop.sh prepare (the only step the desktop
    alone takes); a step only GitHub's runners take is their set-up from a fixed list (disk, apt-get, the caches); a
    runner condition is spelled one of the two ways; a step starting servers runs exactly `[VARS] desktop.sh isolate
    [VARS] <the server command> [its arguments]`, nothing chained."""
    out, steps = [], [s for s in (spec.get("steps") or []) if isinstance(s, dict)]
    if len(steps) < 2 or not steps[0].get("uses", "").startswith("actions/checkout@") \
            or str((steps[0].get("with") or {}).get("clean")) != "${{ " + HOSTED_IF + " }}" \
            or steps[1].get("run") != "scripts/ci/desktop.sh prepare" or steps[1].get("if") != DESKTOP_IF:
        out.append(f"{n}: not the checkout (clean only on GitHub's runners) then desktop.sh prepare on the desktop")
    for i, s in enumerate(steps):
        run, uses, cond = str(s.get("run", "")), s.get("uses", ""), str(s.get("if", ""))
        with_ = s.get("with") or {}
        if "runner.environment" in cond and cond not in (HOSTED_IF, DESKTOP_IF):
            out.append(f"{n} step {i}: a runner condition spelled otherwise ({cond})")
        if cond == DESKTOP_IF and i != 1:
            out.append(f"{n} step {i}: a second step only the desktop takes")
        home_cache = uses.startswith(CACHE_ACTIONS[:2]) and ("~/" in str(with_.get("path", ""))
                                                             or "../upstream" in str(with_.get("path", "")))
        if ("sudo " in run or home_cache or uses.startswith(CACHE_ACTIONS[2:])) and cond != HOSTED_IF:
            out.append(f"{n} step {i}: GitHub's runners' set-up without {HOSTED_IF}")
        if cond == HOSTED_IF:
            parts = [x.strip() for x in run.split("&&")] if run else []
            setup_run = (bool(parts) and not re.search(r"[;|`\n]|\$\(", run)
                         and all(re.match(r"(sudo rm -rf |sudo apt-get |df -h\b)", x) for x in parts)
                         and (s.get("name") or "").startswith(("Free disk space", "System libraries")))
            if not (setup_run or (uses.startswith(CACHE_ACTIONS) and not run)):
                out.append(f"{n} step {i}: only GitHub's runners take it, and it is not their set-up")
        if uses.startswith("foundry-rs/foundry-toolchain") and str(with_.get("cache")) != "${{ " + HOSTED_IF + " }}":
            out.append(f"{n} step {i}: foundry's RPC cache (one home for the desktop's runners) not GitHub's alone")
        if SERVER_ANYWHERE.search(run) and not ISOLATED_SERVER.fullmatch(run.strip()):
            out.append(f"{n} step {i} ({s.get('name')}): starts servers, not as the one command under desktop.sh isolate")
    return out


check("desktop: every job runs on one of GitHub's images by name or is a desktop job with the one condition",
      desktop_set_problems(all_jobs) == [] and {(j.workflow.name, n) for n, j in all_jobs.items()
                                                if (j.workflow.name, n) in DESKTOP_JOBS} == DESKTOP_JOBS)
for wf in ("ci", "sequencer"):
    doc = ci_model.load_yaml((ROOT / ".github" / "workflows" / (wf + ".yml")).read_text())
    hosted_in = ((((doc.get("on") or {}).get("workflow_dispatch") or {}).get("inputs") or {}).get("hosted") or {})
    check(f"desktop: {wf}.yml's manual run has the boolean input hosted, false by default",
          hosted_in.get("type") == "boolean" and str(hosted_in.get("default")).lower() == "false")
for n, j in sorted(all_jobs.items()):
    if (j.workflow.name, n) in DESKTOP_JOBS:
        check(f"desktop: {j.workflow.name} {n}: the checkout, prepare, the runners' set-up and isolate as required",
              desktop_job_problems(n, j.spec) == [])
# Each rule catches what it is for (a copy of a real desktop job, changed).
import copy as _copy  # noqa: E402
_base = all_jobs["sequencer-roundtrip-v040"]


def _mutant(edit):
    spec = _copy.deepcopy(_base.spec)
    edit([s for s in spec["steps"] if isinstance(s, dict)], spec)
    return desktop_job_problems("mutant", spec)


def _set_step(pred, key, value):
    def edit(steps, spec):
        s = next(s for s in steps if pred(s))
        s[key] = value
    return edit


_trip = lambda s: "ci-roundtrip.sh run" in str(s.get("run", ""))  # noqa: E731
for what, edit in {
    "a server command chained after isolate's": _set_step(_trip, "run", "scripts/ci/desktop.sh isolate true && e2e/ci/run.sh"),
    "./e2e/ci/run.sh unwrapped": _set_step(_trip, "run", "./e2e/ci/run.sh"),
    "e2e/ci/run.sh with an argument unwrapped": _set_step(_trip, "run", "e2e/ci/run.sh x"),
    "a server command on a second line": _set_step(_trip, "run", "echo start\ncli/v040/ci-roundtrip.sh run a b c"),
    "the round trip unwrapped": _set_step(_trip, "run", "cli/v040/ci-roundtrip.sh run a b c"),
    "apt-get chained to a test": _set_step(lambda s: str(s.get("run", "")).startswith("sudo apt-get"), "run",
                                           "sudo apt-get install -y x && cargo test"),
    "a runner condition spelled otherwise": _set_step(lambda s: s.get("if") == HOSTED_IF, "if",
                                                      "${{ runner.environment == 'github-hosted' }}"),
    "a check only GitHub's runners take": _set_step(lambda s: str(s.get("name", "")).startswith("Check ("), "if", HOSTED_IF),
    "a second desktop-only step": _set_step(lambda s: str(s.get("name", "")).startswith("Check ("), "if", DESKTOP_IF),
    "sudo without the condition": _set_step(lambda s: str(s.get("run", "")).startswith("sudo rm"), "if", ""),
    "prepare not second": lambda steps, spec: spec["steps"].insert(1, {"run": "true"}),
}.items():
    check(f"desktop: the rules refuse {what}", _mutant(edit) != [])
_odd = {"x": ci_model.Job(_base.workflow, "x", {"runs-on": ["Linux", "pc"], "steps": []}, {})}
check("desktop: a job naming the desktop's labels otherwise is refused", desktop_set_problems(_odd) != [])
# The wrapper: what runs inside it is what the model traces (a command it runs is the command).
iso = ci_model.load_yaml("name: x\non:\n  push:\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n"
                         "      - run: scripts/ci/desktop.sh isolate cargo test --locked -p x\n"
                         "      - run: ../scripts/ci/desktop.sh isolate scripts/ci/sequencer-attest.sh d run\n"
                         "      - run: scripts/ci/desktop.sh prepare cargo test\n")
iso_job = ci_model.Job(ROOT / ".github" / "workflows" / "x.yml", "a", iso["jobs"]["a"], iso)
iso_cmds = [c.argv[:3] for c in ci_model.trace(iso_job, tracked)]
check("desktop: desktop.sh isolate CMD traces as CMD", ["cargo", "test", "--locked"] in iso_cmds
      and any(c[:1] == ["scripts/ci/sequencer-attest.sh"] for c in iso_cmds))
check("desktop: no other desktop.sh command is a wrapper", not any(c[:1] == ["cargo"] and len(c) > 1 and c[1] == "test"
                                                                   for c in iso_cmds[2:]))

# The compile cache: every job that runs cargo starts sccache and routes host rustc calls through scripts/guest-rustc;
# no workflow sets RUSTC_WRAPPER (it would replace scripts/guest-rustc, and the guests would embed their build paths).
for n, j in sorted(all_jobs.items()):
    runs_cargo = any(c.argv and c.argv[0] == "cargo" for c in ci_model.trace(j, tracked))
    if not runs_cargo:
        continue
    uses = [s.get("uses", "") for s in j.steps if isinstance(s, dict)]
    first_cargo = min(int(re.search(r" step (\d+)", c.origin).group(1)) for c in ci_model.trace(j, tracked)
                      if c.argv and c.argv[0] == "cargo")
    cache = [s for s in j.steps if isinstance(s, dict) and s.get("uses", "").startswith("mozilla-actions/sccache-action@")]
    # A job the desktop runners may take compiles through sccache on GitHub's runners only (DESKTOP_CACHE, below).
    desktop = str(j.spec.get("runs-on", "")) == DESKTOP_RUNS_ON
    check(f"cache: {j.workflow.name} job {n} compiles through sccache (pinned, its version pinned) before any cargo",
          len(cache) == 1 and re.fullmatch(r"mozilla-actions/sccache-action@[0-9a-f]{40}", cache[0]["uses"]) is not None
          and re.fullmatch(r"v\d+\.\d+\.\d+", str((cache[0].get("with") or {}).get("version", ""))) is not None
          and j.env.get("FERRATA_RUSTC_CACHE") == (DESKTOP_CACHE if desktop else "sccache")
          and cache[0].get("if", "") == ("runner.environment == 'github-hosted'" if desktop else "")
          and j.env.get("SCCACHE_GHA_ENABLED") == "true"
          and uses.index(cache[0]["uses"]) + 1 < first_cargo)
wrapper_set = subprocess.run(["git", "grep", "-n", "-E", r"^\s*RUSTC_WRAPPER\s*:", "--", ".github/workflows"], cwd=ROOT,
                             capture_output=True, text=True).stdout
check("cache: no workflow sets RUSTC_WRAPPER", wrapper_set == "")
with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR") or None) as d:
    fake = pathlib.Path(d) / "cache"
    fake.write_text("#!/bin/sh\necho \"CACHED $*\"\n")
    fake.chmod(0o755)
    env = dict(os.environ, FERRATA_RUSTC_CACHE=str(fake))

    def gr(*argv, env=env):
        return subprocess.run(["sh", str(ROOT / "scripts" / "guest-rustc"), *argv], env=env, capture_output=True,
                              text=True).stdout.strip()

    check("cache: scripts/guest-rustc sends a host rustc call through the cache", gr("echo", "x") == "x"
          and gr("rustc", "--crate-name", "y").startswith("CACHED rustc"))
    check("cache: a full path to rustc too; clippy-driver (the workspace wrapper) never",
          gr("/opt/bin/rustc", "-") == "CACHED /opt/bin/rustc -" and gr("echo", "clippy-driver") == "clippy-driver")
    env_unset = {k: v for k, v in os.environ.items() if k != "FERRATA_RUSTC_CACHE"}
    check("cache: unset, scripts/guest-rustc runs rustc unchanged", gr("echo", "rustc", env=env_unset) == "rustc")
    guest = subprocess.run(["sh", "-c", 'sed "s|python3 -I .*guest-rustc.py\\"|echo GUEST|" "$1" > "$2"; sh "$2" rustc '
                            '--target riscv32im-risc0-zkvm-elf --crate-name g', "sh", str(ROOT / "scripts" / "guest-rustc"),
                            str(pathlib.Path(d) / "g")], env=env, capture_output=True, text=True).stdout.strip()
    check("cache: a zkVM unit goes to guest-rustc.py, never through the cache", guest.startswith("GUEST")
          and "CACHED" not in guest)

print()
print(f"test_ci_model.py: {npass} passed, {nfail} failed")
sys.exit(1 if nfail else 0)
