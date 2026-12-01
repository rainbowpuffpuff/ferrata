#!/usr/bin/env bash
# Tests of scripts/ci/sequencer-records.sh (sequencer-attest.sh's record checks and path scrubbing), on the
# recorded run of 21 November 2026 and on copies of it changed here; and of the check stages of sequencer-attest.sh and
# sequencer-roundtrip.sh, on the box records of 24 November 2026 and on copies of them changed here. bash, awk, python3;
# no network.
#
#   bash scripts/ci/test-sequencer-records.sh [SCRATCH-DIR]   (default: a new directory under TMPDIR)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
S=${1:-$(mktemp -d "${TMPDIR:-/tmp}/test-sequencer-records.XXXXXX")}
mkdir -p "$S"
S=$(cd "$S" && pwd)
. "$here/sequencer-records.sh"
REC=$repo/e2e/runs/ci-sequencer-attest-2026-11-21/records
npass=0; nfail=0
check() { local what=$1; shift; if "$@"; then echo "ok   $what"; npass=$((npass + 1)); else echo "FAIL $what"; nfail=$((nfail + 1)); fi; }
not() { ! "$@"; }

# The recorded run stopped in `scenarios`: the consumer was never deployed, though programs.tsv lists it.
check "the recorded run's programs.tsv lists the consumer (what the old check accepted)" \
  awk -F'\t' '$1 == "consumer" { f = 1 } END { exit !f }' "$REC/programs.tsv"
check "the recorded run: consumer_deployed says no (no deploy consumer row in run.tsv)" not consumer_deployed "$REC"

# A copy with the consumer's deployment rows, as the attest-private phase writes them.
rm -rf "$S/rec" && mkdir -p "$S/rec" && cp "$REC/programs.tsv" "$REC/run.tsv" "$S/rec/"
n=$(awk -F'\t' '$1 == "consumer" { print $7 }' "$REC/programs.tsv")
row() { printf 'attest-private\t%s\t00\t99\t0\t%s\t-\t0\t0\t0\t0\t0\t0\t-\t1\t0\t0\t-\t-\t-\t-\n' "$1" "$2"; }
{ row "deploy consumer: CreateHeader (immutable) at X" applied
  i=1; while [ "$i" -le "$n" ]; do row "deploy consumer: WriteSegment $i of $n (98304 bytes)" applied; i=$((i + 1)); done
} >> "$S/rec/run.tsv"
check "header and all $n segments applied: deployed" consumer_deployed "$S/rec"
awk -F'\t' -v OFS='\t' '$2 ~ /^deploy consumer: WriteSegment 2 of / { $6 = "reverted" } 1' "$S/rec/run.tsv" > "$S/rec/run2.tsv"
mkdir -p "$S/rec2" && cp "$S/rec/programs.tsv" "$S/rec2/" && mv "$S/rec/run2.tsv" "$S/rec2/run.tsv"
check "one segment reverted: not deployed" not consumer_deployed "$S/rec2"
grep -v 'deploy consumer: CreateHeader' "$S/rec/run.tsv" > "$S/rec2/run.tsv"
check "no header: not deployed" not consumer_deployed "$S/rec2"

# Scrubbing: text files rewritten, binary files and other paths untouched.
B=$S/beside; H=$S/home
rm -rf "$S/out" && mkdir -p "$S/out/records/logs"
printf 'built %s/upstream/lez in %s/.cargo; kept /usr/bin/ld and %sx/not-beside\n' "$B" "$H" "$B" > "$S/out/sequencer-attest.log"
printf 'driver at %s/repo/lez/live\n' "$B" > "$S/out/records/logs/driver.log"
printf 'bin\0ary %s/x' "$B" > "$S/out/records/blocks.borsh"
scrub_paths "$S/out" "$B" "$H"
check "the log: the paths beside the repository and in HOME made relative" \
  grep -q -F 'built ../upstream/lez in ~/.cargo; kept /usr/bin/ld and' "$S/out/sequencer-attest.log"
check "the log: a longer name that only starts like the path is kept" grep -q -F "${B}x/not-beside" "$S/out/sequencer-attest.log"
check "records/logs: scrubbed too" grep -q -F 'driver at ../repo/lez/live' "$S/out/records/logs/driver.log"
check "a binary file untouched" grep -q -a -F "$B/x" "$S/out/records/blocks.borsh"

# With the repository given: its own directory name leaves the records too, absolute or relative from beside it.
R=$B/some-checkout
rm -rf "$S/out2" && mkdir -p "$S/out2"
printf 'tables from %s/lez/results\nCompiling harness (../some-checkout/lez/harness)\nfrom ../other/lez and ../some-checkout-2/x\n' "$R" > "$S/out2/run.log"
scrub_paths "$S/out2" "$B" "$H" "$R"
check "with REPO: the repository's absolute path -> <repo>/" grep -q -F 'tables from <repo>/lez/results' "$S/out2/run.log"
check "with REPO: ../NAME/ written from beside it -> <repo>/" grep -q -F 'Compiling harness (<repo>/lez/harness)' "$S/out2/run.log"
check "with REPO: other paths beside it, and a longer name, kept" grep -q -F 'from ../other/lez and ../some-checkout-2/x' "$S/out2/run.log"
check "with REPO: the checkout's name nowhere left" not grep -q -F 'some-checkout/' "$S/out2/run.log"

# r0vm_of: rzup's layout (r0vm inside cargo-risczero's extension), else an r0vm on PATH of that version.
F=$S/r0vm-homes; rm -rf "$F"; mkdir -p "$F/lez/extensions/v3.0.5-cargo-risczero-x86_64-unknown-linux-gnu" "$F/bin"
fake() { printf '#!/bin/sh\necho "risc0-r0vm %s"\n' "$2" > "$1"; chmod +x "$1"; }
fake "$F/lez/extensions/v3.0.5-cargo-risczero-x86_64-unknown-linux-gnu/r0vm" 3.0.5
check "r0vm_of: the version rzup put in the home's extension" \
  test "$(r0vm_of "$F/lez" 3.0.5)" = "$F/lez/extensions/v3.0.5-cargo-risczero-x86_64-unknown-linux-gnu/r0vm"
check "r0vm_of: another version is not taken from the home" not env PATH=/usr/bin:/bin bash -c '. "$1"; r0vm_of "$2" 3.1.0' _ "$here/sequencer-records.sh" "$F/lez"
fake "$F/bin/r0vm" 3.1.0
check "r0vm_of: an r0vm on PATH that reports the version" \
  test "$(PATH="$F/bin:/usr/bin:/bin" bash -c '. "$1"; r0vm_of "$2" 3.1.0' _ "$here/sequencer-records.sh" "$F/lez")" = "$F/bin/r0vm"
check "r0vm_of: an r0vm on PATH of another version is refused" \
  not env PATH="$F/bin:/usr/bin:/bin" bash -c '. "$1"; r0vm_of "$2" 3.1.1' _ "$here/sequencer-records.sh" "$F/none"

# sequencer-attest.sh's toolchains(): r0vm 3.0.5 from LEZ's guest home for the release candidates (PATH only, as
# before), r0vm 3.1.0 for LEZ v0.4.0 (from LEZ's home or ~/.risc0, named by RISC0_SERVER_PATH and first on PATH).
T=$S/toolchains; rm -rf "$T"; mkdir -p "$T/lez/extensions/v3.0.5-cargo-risczero-x86_64-unknown-linux-gnu" \
  "$T/home/.risc0/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu"
fake "$T/lez/extensions/v3.0.5-cargo-risczero-x86_64-unknown-linux-gnu/r0vm" 3.0.5
fake "$T/home/.risc0/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm" 3.1.0
toolchains_of() { # tag: RISC0_HOME, RISC0_SERVER_PATH and the first PATH entry toolchains() leaves (its own text, run here)
  env -i PATH=/usr/bin:/bin HOME="$T/home" RISC0_HOME_LEZ="$T/lez" LEZ_TAG="$1" BESIDE="$T/none" bash -c \
    '. "$1"; die() { echo "die: $*"; exit 3; }; eval "$(sed -n "/^toolchains() {\$/,/^}\$/p" "$2")"; toolchains;
     echo "$RISC0_HOME|${RISC0_SERVER_PATH:-unset}|${PATH%%:*}"' _ "$here/sequencer-records.sh" "$here/sequencer-attest.sh"
}
check "toolchains: rc3 takes LEZ's home and its r0vm 3.0.5 on PATH, no RISC0_SERVER_PATH" \
  test "$(toolchains_of v0.4.0-rc3)" = "$T/lez|unset|$T/lez/extensions/v3.0.5-cargo-risczero-x86_64-unknown-linux-gnu"
check "toolchains: v0.4.0 keeps LEZ's guest home, takes r0vm 3.1.0 from ~/.risc0 (RISC0_SERVER_PATH, PATH)" \
  test "$(toolchains_of v0.4.0)" = "$T/lez|$T/home/.risc0/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm|$T/home/.risc0/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu"
check "toolchains: v0.4.1 takes r0vm 3.1.0 exactly as v0.4.0 (it shares its RISC Zero generation)" \
  test "$(toolchains_of v0.4.1)" = "$(toolchains_of v0.4.0)"
rm -rf "$T/home/.risc0"
check "toolchains: v0.4.0 without an r0vm 3.1.0 stops" bash -c 'case "$1" in die:*3.1.0*) exit 0 ;; *) exit 1 ;; esac' _ "$(toolchains_of v0.4.0)"

# The round trip's fork: the hook's choice of a public Sepolia RPC (its lines, copied from the hook), with a fake cast
# whose answer depends on the RPC: an error, a block two hours old, a block number that is not a number (it must never
# reach shell arithmetic), a block 15 minutes old.
FB=$S/fork; mkdir -p "$FB/bin" "$FB/work"
cat > "$FB/bin/cast" <<'EOF'
#!/usr/bin/env bash
url="${@: -1}"; now=$(date +%s)
case "$url" in
  *bad*) echo "Error: error sending request for url ($url)" >&2; exit 1 ;;
  *stale*) printf '{"number":"0xba3c4f","timestamp":"%s","hash":"0x%064x"}\n' "$((now - 7200))" 1 ;;
  *evil*) printf '{"number":"a[$(touch PWNED)]","timestamp":"%s","hash":"0x%064x"}\n' "$now" 1 ;;
  *good*) printf '{"number":"0xba3c4f","timestamp":"0x%x","hash":"0x%064x"}\n' "$((now - 900))" 2 ;;
esac
EOF
chmod +x "$FB/bin/cast"
{ grep '^int() ' "$here/sequencer-roundtrip-hook.sh"
  sed -n '/^FORK_RPC=""$/,/^\[ -n "\$FORK_RPC" \] || die/p' "$here/sequencer-roundtrip-hook.sh"; } > "$FB/pick.sh"
fork_pick() { # RPC-LIST: "RPC BLOCK" of the RPC the hook would fork, or "die: WHY"
  (cd "$FB" && PATH="$FB/bin:$PATH" SEPOLIA_RPCS="$1" bash -c '
    set -uo pipefail; W=work; FORK_MAX_AGE=3600; : > work/fork.err
    say() { :; }; die() { echo "die: $*"; exit 1; }; sleep() { :; }
    . ./pick.sh; echo "$FORK_RPC $FORK_BLOCK"')
}
check "fork: the selection's lines found in the hook" test "$(wc -l < "$FB/pick.sh")" -ge 10
check "fork: an RPC that answers with a recent block" test "$(fork_pick https://good.example)" = "https://good.example 12205135"
check "fork: an RPC that errs, then the next" \
  test "$(fork_pick 'https://bad.example https://good.example')" = "https://good.example 12205135"
check "fork: a block two hours old refused, then the next RPC" \
  test "$(fork_pick 'https://stale.example https://good.example')" = "https://good.example 12205135"
fork_fails() { [[ "$(fork_pick "$1")" == die:* ]]; }
check "fork: none usable: the step fails" fork_fails "https://bad.example https://stale.example"
fork_not_evaluated() { test "$(fork_pick "https://evil.example https://good.example")" = "https://good.example 12205135" && test ! -e "$FB/PWNED"; }
check "fork: a block number that is not one is refused, never evaluated" fork_not_evaluated

# The check stages of sequencer-attest.sh and sequencer-roundtrip.sh on the box records of 24 November 2026 (the
# scripts of review round 1): the record as it is passes; each change that makes a designed property false fails it
# (review round 1's mutations, among them the five its check had let pass). FERRATA_CI_NOW: the check's clock, an hour
# after the attest data's finalized block, half an hour after the round trip's fork block.
BOX=$repo/e2e/runs/ci-sequencer-2026-11-24
t_of() { python3 -I -c 'import datetime, json, sys; d = json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d = d[k]
print(int(datetime.datetime.strptime(d, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()) + int(sys.argv[3]))' "$@"; }
A_NOW=$(t_of "$BOX/attest/fresh/check.json" finalizedTime 3600)
R_NOW=$(t_of "$BOX/roundtrip/run/facts.json" fork.time 1800)
PERIOD=$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["periods"][0]["period"])' "$BOX/attest/fresh/check.json")
# stage_check KIND NAME [VAR=VALUE...] -- CHANGE: a copy of the box record of KIND, CHANGE run inside it, then the check
# stage under the given environment; the stage's status is the function's.
stage_check() {
  local kind=$1 name=$2 d now; shift 2
  local envs=(); while [ "$1" != -- ]; do envs+=("$1"); shift; done; shift
  d=$S/checks/$kind-$name; rm -rf "$d"; mkdir -p "$S/checks"; cp -r "$BOX/$kind" "$d"
  (cd "$d" && eval "$1")
  if [ "$kind" = attest ]; then now=$A_NOW; else now=$R_NOW; fi
  env -u GITHUB_ACTIONS -u GITHUB_STEP_SUMMARY FERRATA_CI_NOW="$now" ${envs[@]+"${envs[@]}"} \
    bash "$here/sequencer-$kind.sh" "$d" check > "$d.log" 2>&1
}
set_json() { # FILE KEY.PATH JSON-VALUE
  python3 -I -c 'import json, sys; p, k, v = sys.argv[1:]; d = json.load(open(p)); o = d
ks = k.split(".")
for x in ks[:-1]: o = o[x]
o[ks[-1]] = json.loads(v); json.dump(d, open(p, "w"))' "$@"
}
check "attest: the box record passes its check" stage_check attest as-recorded -- ':'
check "attest: a period update's Finish refused fails it" not stage_check attest period-finish-refused -- \
  "awk -F'\t' -v OFS='\t' '\$2 == \"fresh A period $PERIOD update Finish (step 3)\" { \$6 = \"refused\"; \$7 = 40 } 1' records/run.tsv > x && mv x records/run.tsv"
check "attest: under GitHub Actions, the private phase left out (phases.txt and rows) fails it" \
  not stage_check attest private-left-out GITHUB_ACTIONS=true -- \
  "sed -i 's/ fresh-private//' phases.txt && awk -F'\t' '\$1 != \"fresh-private\"' records/run.tsv > x && mv x records/run.tsv"
check "attest: a local run without the private phase passes, its check saying incomplete" \
  stage_check attest private-left-out-locally -- \
  "sed -i 's/ fresh-private//' phases.txt && awk -F'\t' '\$1 != \"fresh-private\"' records/run.tsv > x && mv x records/run.tsv"
check "attest: ... and its summary says INCOMPLETE" \
  bash -c 'env -u GITHUB_ACTIONS -u GITHUB_STEP_SUMMARY bash "$1" "$2" summary > /dev/null 2>&1; grep -q "^\*\*INCOMPLETE" "$2/README.md"' \
  _ "$here/sequencer-attest.sh" "$S/checks/attest-private-left-out-locally"
check "attest: the data 14 days older fails it" not stage_check attest data-14-days-old -- \
  "python3 -I -c 'import datetime as D, json; p = \"fresh/check.json\"; c = json.load(open(p)); f = \"%Y-%m-%dT%H:%M:%SZ\"
for k in (\"finalizedTime\", \"bootstrapTime\"): c[k] = (D.datetime.strptime(c[k], f) - D.timedelta(days=14)).strftime(f)
json.dump(c, open(p, \"w\"))'"
check "attest: a finalized block over fresh-check's bound when fetched fails it" not stage_check attest fetched-stale -- \
  "$(declare -f set_json); set_json fresh/check.json finalizedAgeS 9000"
check "attest: one refusal more (CallAttest refused) fails it" not stage_check attest one-refusal-more -- \
  "awk -F'\t' -v OFS='\t' '\$2 == \"fresh consumer CallAttest: the Transfer log\" { \$6 = \"refused\"; \$7 = 215 } 1' records/run.tsv > x && mv x records/run.tsv"
# The v0.4.0 box record (sequencer-attest-v040's commands on the build box, 28 November 2026, e2e/runs/ci-sequencer-
# attest-v040/): it passes its check with FERRATA_CI_LEZ_TAG=v0.4.0, where fresh-private applies two transactions (the
# private account's pending credit received, then AttestPrivately); without the credit's row, or with AttestPrivately
# refused, it fails.
V40=$repo/e2e/runs/ci-sequencer-attest-v040
V40_NOW=$(t_of "$V40/fresh/check.json" finalizedTime 3600)
stage_check40() { # NAME CHANGE
  local d=$S/checks/v040-$1; rm -rf "$d"; mkdir -p "$S/checks"; cp -r "$V40" "$d"; (cd "$d" && eval "$2")
  env -u GITHUB_ACTIONS -u GITHUB_STEP_SUMMARY FERRATA_CI_NOW="$V40_NOW" FERRATA_CI_LEZ_TAG=v0.4.0 \
    bash "$here/sequencer-attest.sh" "$d" check > "$d.log" 2>&1
}
check "attest v0.4.0: the box record passes its check" stage_check40 as-recorded ':'
check "attest v0.4.0: without the pending credit's row it fails" not stage_check40 no-credit \
  "awk -F'\t' '!(\$1 == \"fresh-private\" && index(\$2, \"receive a pending credit of \") == 1)' records/run.tsv > x && mv x records/run.tsv"
check "attest v0.4.0: AttestPrivately refused fails it" not stage_check40 private-refused \
  "awk -F'\t' -v OFS='\t' '\$2 == \"fresh private attestation (consumer AttestPrivately), real proof\" { \$6 = \"refused\"; \$7 = 1 } 1' records/run.tsv > x && mv x records/run.tsv"
# A v0.4.1 run's check holds its record to the run's tag and the chain's zone (LEZ #1168): the v0.4.0 box record, run
# as v0.4.1, fails on all three (its environment.md names LEZ v0.4.0; the driver of a v0.4.0 run writes no
# channel-id.txt, and its transcript never asked getZoneId). The v0.4.1 box record below passes it.
stage_check41() { # NAME CHANGE
  local d=$S/checks/v041-$1; rm -rf "$d"; mkdir -p "$S/checks"; cp -r "$V40" "$d"; (cd "$d" && eval "$2")
  env -u GITHUB_ACTIONS -u GITHUB_STEP_SUMMARY FERRATA_CI_NOW="$V40_NOW" FERRATA_CI_LEZ_TAG=v0.4.1 \
    bash "$here/sequencer-attest.sh" "$d" check > "$d.log" 2>&1
}
check "attest v0.4.1: a v0.4.0 record does not pass it (its environment.md names another LEZ)" not stage_check41 v040-record ':'
check "attest v0.4.1: what fails it says the tag, the channel id and the zone id, each" \
  bash -c 'for w in "MISSING: the run.s LEZ is v0.4.1" "MISSING: the channel id" "MISSING: the private transcript"; do grep -q "$w" "$1" || exit 1; done' _ "$S/checks/v041-v040-record.log"
check "attest v0.4.1: with the tag's line, the channel id and a getZoneId transcript it holds (the rest is v0.4.0's check, which the record passes)" \
  stage_check41 forged-v041 \
  "sed -i 's/^- LEZ: v0.4.0, commit a255b42c0fc80d1cb219454a3a1f5ec3b5d92115, source tree unmodified\$/- LEZ: v0.4.1, commit 347821138182b9daf09b5a8472ef003d959f51b2, source tree unmodified/' records/environment.md
   printf '%s' 63a6c0e5dc38b74e26c1b4d5e6d37b1b1b0f8bf5c9bf3c68b1d1a26a1c94a9f6 > records/channel-id.txt
   grep -m1 '\"method\":\"getPublications\"' records/private/attest/rpc-transcript.jsonl | sed 's/getPublications/getZoneId/' >> records/private/attest/rpc-transcript.jsonl"
# The v0.4.1 box record (sequencer-attest-v041's commands on the build machine, 1 December 2026, e2e/runs/ci-sequencer-
# attest-v041/): it passes its check with FERRATA_CI_LEZ_TAG=v0.4.1; without its channel id, or with AttestPrivately
# refused, it fails.
V41=$repo/e2e/runs/ci-sequencer-attest-v041
V41_NOW=$(t_of "$V41/fresh/check.json" finalizedTime 3600)
stage_check41r() { # NAME TAG CHANGE
  local d=$S/checks/v041r-$1; rm -rf "$d"; mkdir -p "$S/checks"; cp -r "$V41" "$d"; (cd "$d" && eval "$3")
  env -u GITHUB_ACTIONS -u GITHUB_STEP_SUMMARY FERRATA_CI_NOW="$V41_NOW" FERRATA_CI_LEZ_TAG="$2" \
    bash "$here/sequencer-attest.sh" "$d" check > "$d.log" 2>&1
}
check "attest v0.4.1: the box record passes its check" stage_check41r as-recorded v0.4.1 ':'
check "attest v0.4.1: without its channel id it fails" not stage_check41r no-channel v0.4.1 'rm records/channel-id.txt'
check "attest v0.4.1: AttestPrivately refused fails it" not stage_check41r private-refused v0.4.1 \
  "awk -F'\t' -v OFS='\t' '\$2 == \"fresh private attestation (consumer AttestPrivately), real proof\" { \$6 = \"refused\"; \$7 = 1 } 1' records/run.tsv > x && mv x records/run.tsv"
check "roundtrip: the box record passes its check" stage_check roundtrip as-recorded -- ':'
check "roundtrip: a burn FAILED line beside its ok line fails it" not stage_check roundtrip burn-failed-and-ok -- \
  "awk -F'\t' -v OFS='\t' '\$1 == \"burn\" { print \"burn\", \"FAILED\", 180, \"not in a block after 3 min\" } 1' run/steps.tsv > x && mv x run/steps.tsv"
check "roundtrip: the fees step missing fails it" not stage_check roundtrip fees-missing -- \
  "awk -F'\t' '\$1 != \"fees\"' run/steps.tsv > x && mv x run/steps.tsv"
check "roundtrip: two steps swapped fails it" not stage_check roundtrip steps-swapped -- \
  "awk 'NR == 7 { held = \$0; next } { print } NR == 8 { print held }' run/steps.tsv > x && mv x run/steps.tsv"
check "roundtrip: a fork block two hours old when forked fails it" not stage_check roundtrip fork-stale -- \
  "$(declare -f set_json); set_json run/facts.json fork.ageS 7200"
check "roundtrip: the check four hours after the fork fails it" not stage_check roundtrip checked-late -- \
  "$(declare -f set_json); set_json run/facts.json fork.time '\"$(date -u -d "@$((R_NOW - 1800 - 14400))" +%Y-%m-%dT%H:%M:%SZ)\"'"
check "roundtrip: the replayed release accepted fails it" not stage_check roundtrip replay-accepted -- \
  "$(declare -f set_json); set_json run/facts.json release.replay.callExit 0 && : > run/eth/replay.txt"
check "roundtrip: the release short-paid fails it" not stage_check roundtrip short-paid -- \
  "$(declare -f set_json); set_json run/facts.json release.recipientBalanceWei '\"996000000000000\"'"

# cli/v040/roundtrip.sh installs the tag's zone-reading wrapper as TOOLS/ci_zone: ci-zone-040.sh (v0.4.0, unmodified
# since the recorded run whose tools.sha256 names it) runs the ci_zone_040 beside it, ci-zone-041.sh (v0.4.1) the
# ci_zone_041; each refuses without its binary.
Z=$S/ci-zone; rm -rf "$Z"; mkdir -p "$Z"
for b in ci_zone_040 ci_zone_041; do printf '#!/bin/sh\necho "%s $*"\n' "$b" > "$Z/$b"; chmod +x "$Z/$b"; done
install -m 755 "$repo/cli/v040/ci-zone-040.sh" "$Z/ci040"
install -m 755 "$repo/cli/v040/ci-zone-041.sh" "$Z/ci041"
check "ci-zone-040 (v0.4.0): runs the ci_zone_040 beside it" test "$("$Z/ci040" genesis --identity x)" = "ci_zone_040 genesis --identity x"
check "ci-zone-041 (v0.4.1): runs the ci_zone_041 beside it" test "$("$Z/ci041" genesis --identity x)" = "ci_zone_041 genesis --identity x"
rm -f "$Z/ci_zone_041"
check "ci-zone-041: without its binary beside it, it refuses" not "$Z/ci041" genesis

# The round trip's choices that depend on the LEZ tag (the hook's rt_tag_choices): on the release candidates the rows,
# the deposit and ci_zone as before v0.4.0, whatever FERRATA_CI_CHECKPOINT_ROW says; on v0.4.0 its own (review round 2,
# M6: an ungated read of that variable on rc passed every test here before).
# rt_tag_choices names the v0.4.1 guests' table through $REPO (the hook's own variable); give it the repository.
export REPO="$repo"
eval "$(sed -n '/^rt_tag_choices() {$/,/^}$/p' "$here/sequencer-roundtrip-hook.sh")"
tag_choices_are() {
  ( if [ -n "$1" ]; then export LEZ_TAG=$1; else unset LEZ_TAG; fi
    if [ -n "$2" ]; then export FERRATA_CI_CHECKPOINT_ROW=$2; else unset FERRATA_CI_CHECKPOINT_ROW; fi
    rt_tag_choices
    [ "$ATTEST_ROW $BRIDGE_DEFAULT $CPB_ROW ${DEPOSIT_NAMES_SEQUENCER:-0} ${CI_ZONE_IN_LEZ_HOME:-0}" = "$3" ] )
}
for tag in "" v0.4.0-rc1 v0.4.0-rc3; do
  for row in "" checkpoint_b_040; do
    check "round trip, LEZ_TAG '${tag:-unset}', FERRATA_CI_CHECKPOINT_ROW '${row:-unset}': rc rows, checkpoint_b_31, no sequencer on the deposit, ci_zone as before" \
      tag_choices_are "$tag" "$row" "ferrata_lez ferrata_bridge_lezfee checkpoint_b_31 0 0"
  done
done
check "round trip on v0.4.0: the *_040 rows, checkpoint_b_31 by default, the deposit names the sequencer, ci_zone in the LEZ home" \
  tag_choices_are v0.4.0 "" "ferrata_lez_040 ferrata_bridge_040 checkpoint_b_31 1 1"
check "round trip on v0.4.0: FERRATA_CI_CHECKPOINT_ROW names the rule (B) guest" \
  tag_choices_are v0.4.0 checkpoint_b_040 "ferrata_lez_040 ferrata_bridge_040 checkpoint_b_040 1 1"
# The vault and the checkpoint's prover follow the rule (B) guest (internal review F-1): FerrataVaultV040 and a prover in
# the input only for the post-F-1 checkpoint_b_lez040, on v0.4.0; FerrataVault v5's 17 words everywhere else.
vault_choices_are() {
  ( if [ -n "$1" ]; then export LEZ_TAG=$1; else unset LEZ_TAG; fi
    if [ -n "$2" ]; then export FERRATA_CI_CHECKPOINT_ROW=$2; else unset FERRATA_CI_CHECKPOINT_ROW; fi
    rt_tag_choices
    [ "$VAULT_CONTRACT ${PROVER_IN_JOURNAL:-0}" = "$3" ] )
}
for tag in "" v0.4.0-rc1 v0.4.0-rc3; do
  check "round trip, LEZ_TAG '${tag:-unset}' with checkpoint_b_lez040 named: FerrataVault, no prover (rc ignores the row)" \
    vault_choices_are "$tag" checkpoint_b_lez040 "FerrataVault 0"
done
check "round trip on v0.4.0 with checkpoint_b_31 (the default): FerrataVault, no prover" vault_choices_are v0.4.0 "" "FerrataVault 0"
check "round trip on v0.4.0 with the post-F-1 checkpoint_b_lez040: FerrataVaultV040 and a prover in the checkpoint's input" \
  vault_choices_are v0.4.0 checkpoint_b_lez040 "FerrataVaultV040 1"
# v0.4.1 (released 30 Nov 2026): the plain rows (of lez/results/v0.4.1/ids-v0.4.1.tsv, not docs/image-ids.md's rc1
# rows of the same names), the post-F-1 rule (B) guest by default, the deposit and ci_zone as on v0.4.0.
check "round trip on v0.4.1: the plain rows, checkpoint_b_lez040 by default, the deposit names the sequencer, ci_zone in the LEZ home" \
  tag_choices_are v0.4.1 "" "ferrata_lez ferrata_bridge checkpoint_b_lez040 1 1"
check "round trip on v0.4.1: FERRATA_CI_CHECKPOINT_ROW names the rule (B) guest" \
  tag_choices_are v0.4.1 checkpoint_b_040 "ferrata_lez ferrata_bridge checkpoint_b_040 1 1"
check "round trip on v0.4.1 (its default checkpoint_b_lez040): FerrataVaultV040 and a prover in the checkpoint's input" \
  vault_choices_are v0.4.1 "" "FerrataVaultV040 1"
# expected_id: on v0.4.1 the LEZ guests' rows come from lez/results/v0.4.1/ids-v0.4.1.tsv; a row that table has not
# (checkpoint_b_lez040, release_31) falls back to docs/image-ids.md, and the earlier tags never read the table.
REPO="$repo"; export REPO
eval "$(grep '^docs_id() {' "$here/sequencer-roundtrip-hook.sh")"
eval "$(sed -n '/^expected_id() {$/,/^}$/p' "$here/sequencer-roundtrip-hook.sh")"
V041_LEZ=0x$(awk -F'\t' '$1 == "ferrata_lez" { sub(/^0x/, "", $2); print $2 }' "$repo/lez/results/v0.4.1/ids-v0.4.1.tsv")
expected_id_of() { ( if [ -n "$1" ]; then export LEZ_TAG=$1; else unset LEZ_TAG; fi; rt_tag_choices; expected_id "$2" ); }
check "expected_id on v0.4.1: ferrata_lez is the v0.4.1 table's own id, not docs/image-ids.md's rc1 row" \
  test "$(expected_id_of v0.4.1 ferrata_lez)" = "$V041_LEZ" -a "$(expected_id_of v0.4.1 ferrata_lez)" != "$(expected_id_of "" ferrata_lez)"
check "expected_id on v0.4.1: a row the v0.4.1 table has not falls back to docs/image-ids.md (checkpoint_b_lez040)" \
  test "$(expected_id_of v0.4.1 checkpoint_b_lez040)" = "$(expected_id_of v0.4.0-rc1 checkpoint_b_lez040)"
# Nothing else in the hook reads the tag, but the zone genesis note.
check "the round trip hook reads LEZ_TAG only in rt_tag_choices and its genesis note" \
  test "$(sed '/^rt_tag_choices() {$/,/^}$/d' "$here/sequencer-roundtrip-hook.sh" | grep -v '^ *#' | grep -c 'LEZ_TAG')" = 1

echo
echo "test-sequencer-records.sh: $npass passed, $nfail failed"
[ "$nfail" = 0 ]
