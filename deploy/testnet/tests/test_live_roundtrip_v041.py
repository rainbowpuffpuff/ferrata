#!/usr/bin/env python3
"""deploy/testnet/V041-LIVE-ROUNDTRIP.md's own shell and claims, taken from the runbook's text and run here (nothing
is sent):
- every `sh` block parses (bash -n);
- §2.0's zone_check (getZoneId, compared with the redeploy's record) with a stand-in sequencer answer: the same zone
  with and without 0x passes, another zone, no answer and no recorded ZONE stop;
- the image ids the deltas name are the ones the tree records: the bridge program's and the attestation program's
  ids in lez/results/v0.4.1/ids-v0.4.1.tsv, and the wallet's lez-041 constant (cli/wallet/src/deployed.rs) equals the
  bridge's;
- every command the deltas give is one the tree can run: lez-read.py's flags as the deltas use them, and the exact
  lez-version lines the deltas grep for are the ones cli/src/main.rs prints; the deltas name no ferrata command the
  v0.4.0 runbook does not already hold (their flags are that runbook's to check);
- the deltas' honesty pins: the v0.4.1 zone round trip is said not to be in this tree while it is not, and V041-REDEPLOY.md
  is said to be missing while it is (each pin flips with the file it names, so the doc must move with them).
Run: python3 -I deploy/testnet/tests/test_live_roundtrip_v041.py"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUNBOOK = (HERE.parent / "V041-LIVE-ROUNDTRIP.md").read_text()
V040 = (HERE.parent / "V040-LIVE-ROUNDTRIP.md").read_text()
FAILED = []

SCRATCH = ROOT / ".scratch"


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def function(name):
    """The runbook's shell function `name`: from its `name() {` line to the first line that is `}`."""
    lines = RUNBOOK.splitlines()
    start = next((i for i, x in enumerate(lines) if x.startswith(f"{name}() {{")), None)
    if start is None:
        return ""
    end = next(i for i in range(start, len(lines)) if lines[i] == "}")
    return "\n".join(lines[start:end + 1]) + "\n"


def bash(script, env=None, timeout=60):
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-v041-", dir=SCRATCH) as cwd:
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=timeout, cwd=cwd,
                           env={**os.environ, **(env or {})})
    return r.returncode, r.stdout + r.stderr


blocks = re.findall(r"^```sh\n(.*?)^```$", RUNBOOK, re.M | re.S)
bad = []
for i, b in enumerate(blocks):
    r = subprocess.run(["bash", "-n"], input=b, capture_output=True, text=True)
    if r.returncode:
        bad.append(f"block {i}: {r.stderr.strip()[:200]}")
check(f"every sh block of the deltas parses ({len(blocks)} blocks)", blocks and not bad, "; ".join(bad))

# §2.0's zone_check: a stand-in curl answers getZoneId as the deltas' pre-flight reads it; jq is the real one.
CURL_STUB = """#!/usr/bin/env bash
echo "curl $*" >> "$LOG"
printf '%s' "$CURL_ANSWER"
"""
zone_fn = function("zone_check")
check("the deltas define zone_check and §2.0 keeps its output", bool(zone_fn) and "zone_check | tee zone.txt" in RUNBOOK)
SCRATCH.mkdir(exist_ok=True)   # the tree's git-ignored scratch, not deploy/testnet/tests/
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-v041-", dir=SCRATCH) as d:
    d = pathlib.Path(d)
    (d / "bin").mkdir()
    (d / "bin" / "curl").write_text(CURL_STUB)
    (d / "bin" / "curl").chmod(0o755)
    path = f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}"

    def zone(answer, recorded):
        return bash(zone_fn + "zone_check", {"PATH": path, "LOG": str(d / "log"), "CURL_ANSWER": answer,
                                             "FERRATA_SEQUENCER": "http://127.0.0.1:9/rpc", "ZONE": recorded})

    zone_id = "a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"
    for label, answer, recorded, want in (
        ("the recorded zone, as the sequencer serves it (no prefix)", f'{{"result": "{zone_id}"}}', zone_id, 0),
        ("the same with 0x on both", f'{{"result": "0x{zone_id}"}}', "0x" + zone_id, 0),
        ("the recorded zone with 0x, the answer without", f'{{"result": "{zone_id}"}}', "0x" + zone_id, 0),
        ("another chain's zone", f'{{"result": "{"0" * 64}"}}', zone_id, 1),
        ("no zone id in the answer", '{"result": null}', zone_id, 1),
        ("an error answer (not a v0.4.1 network)", '{"error": {"code": -32601, "message": "Method not found"}}', zone_id, 1),
        ("no recorded ZONE", f'{{"result": "{zone_id}"}}', "", 1),
    ):
        rc, out = zone(answer, recorded)
        check(f"§2.0 zone_check, {label}: {'match' if want == 0 else 'STOP'}",
              rc == want and ("zone matches" in out if want == 0 else "STOP:" in out), out)

# The image ids the deltas name: the tree's own records, not new claims.
IDS = ROOT / "lez/results/v0.4.1/ids-v0.4.1.tsv"
rows = {}
for line in IDS.read_text().splitlines():
    guest, image, _binary, _bytes, _elf = line.split("\t")
    rows[guest] = image.removeprefix("0x")
check("ids-v0.4.1.tsv holds the bridge and the attestation program", "ferrata_bridge" in rows and "ferrata_lez" in rows)
bridge, attestation = rows.get("ferrata_bridge", ""), rows.get("ferrata_lez", "")
check("the deltas name the bridge program's v0.4.1 image id in full", bridge and bridge in RUNBOOK)
check("the deltas name the bridge program's id in the short form too", "0xb6cafbf7…" in RUNBOOK)
check("the deltas name the attestation program's v0.4.1 image id in full", attestation and attestation in RUNBOOK)
deployed = (ROOT / "cli/wallet/src/deployed.rs").read_text()
m = re.search(r'#\[cfg\(feature = "lez-041"\)\]\npub const F13_IMAGE_ID: \[u8; 32\] = hex32\("([0-9a-f]{64})"\);', deployed)
check("the wallet's lez-041 constant is the bridge program's recorded id", m is not None and m.group(1) == bridge,
      m.group(1) if m else "no lez-041 constant found")

# Every command the deltas give is one the tree can run.
help_text = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/lez-read.py"), "--help"],
                           capture_output=True, text=True, check=False).stdout
check("the deltas' lez-read line uses lez-read's own flags",
      "--lez" in help_text and "--json" in help_text and "head" in help_text
      and '--lez "${FERRATA_SEQUENCER%/rpc}" --json head' in RUNBOOK)
main_rs = (ROOT / "cli/src/main.rs").read_text()
check("the lez-version lines the deltas grep for are the ones the CLI prints",
      'out.line(format!("this ferrata: LEZ {}", lezver::BUILT_FOR));' in main_rs
      and '"match: this ferrata may sign and send there"' in main_rs
      and "grep -q '^this ferrata: LEZ v0\\.4\\.1$' lez-version.txt" in RUNBOOK
      and "grep -q '^match: this ferrata may sign and send there$' lez-version.txt" in RUNBOOK)
ferrata_calls = {re.sub(r'"\$[A-Za-z_{}%]*"', 'ARG', l.strip()) for l in RUNBOOK.splitlines()
                 if l.strip().startswith("ferrata ")}
check("the deltas' only ferrata command is the pre-flight's lez-version read (the rest are the v0.4.0 runbook's)",
      ferrata_calls == {'ferrata --sequencer ARG lez-version | tee lez-version.txt   '
                        "# this ferrata: LEZ v0.4.1 / match: this ferrata may sign and send there"},
      "; ".join(sorted(ferrata_calls)))

# Honesty pins: what the deltas say about the pieces that do not exist yet.
run_dir = ROOT / "e2e/runs/zone-bridge-v041"
if run_dir.exists():
    check("the v0.4.1 zone round trip is in the tree: the deltas no longer say it is not",
          "not in this tree" not in RUNBOOK)
else:
    check("the v0.4.1 zone round trip is not in the tree, and the deltas say so and claim no pass",
          "not in this tree" in RUNBOOK and "no run of it is recorded" in RUNBOOK.replace("\n", " ")
          and not re.search(r"zone-bridge-v041[^\n]{0,80}(OK|accepted|passed)", RUNBOOK.replace("claims it passed", "")))
redeploy = HERE.parent / "V041-REDEPLOY.md"
if redeploy.exists():
    check("V041-REDEPLOY.md is in the tree and the deltas name it", "V041-REDEPLOY.md" in RUNBOOK)
else:
    check("V041-REDEPLOY.md is not in the tree and the deltas say so",
          "holds no `V041-REDEPLOY.md` yet" in RUNBOOK)
check("the deltas point at ADR 0067 for the checkpoint programs staying v0.4.0's",
      "ADR 0067" in RUNBOOK and (ROOT / "docs/decisions/0067-lez-v041-is-a-selector-tag-of-v040s-generation.md").exists())
check("the deltas never edit the v0.4.0 runbook's claims (each names its own sections)",
      "V040-LIVE-ROUNDTRIP.md" in RUNBOOK and "D=\"$(git rev-parse" not in RUNBOOK)

# Round 6: the names the deltas quote, checked against the tree's own scripts (past parsing the blocks).
gates_src = (HERE.parent / "v040-gates.py").read_text()
gates_block = re.search(r"GATES_V041 = \((.*?)\n\n\nGATES = ", gates_src, re.S).group(1)
gate_names = set(re.findall(r'\("([a-z0-9-]+)",', gates_block))
quoted = set(re.findall(r"`(roundtrip-v041|zone-pins|zone-bridge-v041)`", RUNBOOK))
check("the gate the deltas name is one the gates script runs on --tag v0.4.1",
      quoted == {"roundtrip-v041"} and quoted <= gate_names,
      f"quoted {sorted(quoted)}, the script's gates {sorted(gate_names)}")

if redeploy.exists():
    rtext = redeploy.read_text()
    check("the deltas' zone record is the redeploy's own (the path its §3.5 writes)",
          "/var/lib/ferrata/status/zone/zone-id.txt" in RUNBOOK
          and "/var/lib/ferrata/status/zone/zone-id.txt" in rtext
          and "zl_zone_id" in (ROOT / "checkpoint/attestor/zone-lib.sh").read_text())

main_rs = (ROOT / "cli/src/main.rs").read_text()
enum = re.search(r"enum Command \{(.*?)\n\}", main_rs, re.S).group(1)
variants = {re.sub(r"(?<!^)(?=[A-Z])", "-", v).lower()
            for v in re.findall(r"^    ([A-Z][A-Za-z0-9]*)[ ,{]", enum, re.M)}
subs = {m.group(1) for m in (re.match(r'ferrata(?:\s+(?:--?\S+|"\$[^"]*"))*\s+([a-z][a-z0-9-]*)', l.split("#")[0].strip())
         for l in RUNBOOK.splitlines() if l.strip().startswith("ferrata ")) if m}
check("every ferrata subcommand the deltas name is one the CLI has (no invented reader)",
      subs <= variants and "ferrata lez-read" not in RUNBOOK, f"{sorted(subs - variants)}")

# Round 8: ZONE is fetched from the host's record (a command the deltas give), and the FERRATA_ZONE_ID statement is
# held to the host's own files — no script, unit or env file of the host sets the pin, and the only host service that
# reads it is the gas-drop relayer, whose unit runs the relayer with --sequencer.
ZONE_LINE = ('ZONE="$("$D" sh \'set -eu; cat /var/lib/ferrata/status/zone/zone-id.txt\' | head -n 1 | cut -f 2)"')
check("§2.0 fetches ZONE from the redeploy's record over \"$D\" sh (the record its §3.5 wrote)",
      ZONE_LINE in RUNBOOK and 'printf \'the redeploy recorded zone %s\\n\' "$ZONE"' in RUNBOOK)
# deploy.sh sh prints the SSM invocation's status, stdout and stderr, tab-separated (deploy.sh's ssm(): `--query
# '[Status,StandardOutputContent,StandardErrorContent]' --output text`): the line takes the stdout field, the zone alone
_zone = "ab" * 32
_d = ('D() { printf "Success\\t%s\\n\\t\\n" "' + _zone + '"; }\n'
      + ZONE_LINE.replace('"$D" sh \'set -eu; cat /var/lib/ferrata/status/zone/zone-id.txt\'', "D") + '\nprintf %s "$ZONE"')
_r = subprocess.run(["bash", "-c", _d], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
check("the ZONE line reads the zone alone out of deploy.sh sh's tab-separated answer", _r.stdout == _zone,
      _r.stdout + _r.stderr)
host = ROOT / "deploy/testnet/host"
host_files = [p for p in host.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
host_files += list((ROOT / "deploy/testnet").glob("*.sh"))


def sets_zone_id(path):
    try:
        return "FERRATA_ZONE_ID=" in path.read_text()
    except UnicodeDecodeError:   # a binary beside the scripts (a packed archive, not a host script)
        return False


sets_it = [str(p.relative_to(ROOT)) for p in host_files if sets_zone_id(p)]
check("no host script, unit or env file sets FERRATA_ZONE_ID (the deltas say so, naming the gas-drop relayer's env file)",
      not sets_it and "nowhere\non the host" in RUNBOOK, f"set by {sets_it}")
gasdrop = (host / "systemd/ferrata-gasdrop.service").read_text()
check("the deltas' reason the relayer is a lez-041 build: the gas-drop relayer's unit runs ferrata-relayer with "
      "--sequencer (with a sequencer the relayer checks the network's LEZ at startup)",
      re.search(r"(?m)^ExecStart=/opt/ferrata/bin/ferrata-relayer --gas-drops-only --sequencer ", gasdrop) is not None
      and "gas-drop relayer, whose" in RUNBOOK and "--sequencer" in RUNBOOK)
updater = list((ROOT / "lez/updater").rglob("*.rs"))
check("ferrata-day1 and ferrata-updater (lez/updater) read no FERRATA_ZONE_ID: they take the zone from the chain",
      not any("FERRATA_ZONE_ID" in p.read_text() for p in updater)
      and "do not read it at all" in RUNBOOK)

print(f"{'FAILED ' + str(len(FAILED)) if FAILED else 'all passed'}")
sys.exit(1 if FAILED else 0)
