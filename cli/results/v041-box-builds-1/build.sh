#!/usr/bin/env bash
# The v0.4.1 clients (the seven tools of cli/results/v040-box-builds-4, on LEZ v0.4.1) and the two host binaries of
# lez/updater/sequencer (ferrata-day1, ferrata-updater) from one commit's tree, every step's exit status recorded: the
# script exits non-zero, and logs/steps.txt ends in FAILED instead of ALL PASSED, when any step fails or is skipped
# (review k29 L-2 against build-2's script, which went on past failures and exited 0). One run makes both records the
# v0.4.1 redeploy's host-binaries gate reads (deploy/testnet/v040-gates.py --tag v0.4.1): the clients'
# cli/results/v041-box-builds-N (SHA256SUMS, logs, this script) and lez/results/v0.4.1/host-binaries.sha256.
#
#   TOOLS=DIR bash build.sh WORK COMMIT ARCHIVE_SHA256
#
#   WORK            a new folder holding src.tar (`git archive COMMIT` of this repository) and upstream/lez-v0.4.1 (LEZ
#                   v0.4.1 at 34782113, as scripts/fetch-upstream.sh clones it); the build's own HOME and CARGO_HOME are
#                   WORK/home (its registry may be seeded beforehand: LEZ v0.4.1's lockfiles point logos-blockchain at
#                   its 0.4.0 tag, so the resolve needs the git database or the network)
#   COMMIT          the commit src.tar was made from (its pax header names it: `git get-tar-commit-id`)
#   ARCHIVE_SHA256  src.tar's sha256 where it was made
#   TOOLS           a home whose .rustup and .cargo/bin hold the toolchains (Rust 1.98.1, cli/rust-toolchain.toml),
#                   used read-only
# The build sees only the environment this script sets: it starts again under `env -i`, keeping PATH, TOOLS,
# LIBCLANG_PATH and FERRATA_SCRUB_DENY (if set; the last only for the final scrub), so no caller variable (RUSTFLAGS, RUSTC_WRAPPER, RUSTUP_TOOLCHAIN, CC_<target>, CFLAGS, ...)
# reaches it (the restart is marked by an argument, not a variable a caller could set, and the restarted script refuses
# any other variable it can see), and it refuses a Cargo configuration file in WORK, any folder above it, or CARGO_HOME
# (Cargo reads those whatever CARGO_HOME says); info lists the environment's names.
#
# Steps, each logged in logs/<step>.log; logs/steps.txt has "<step> exit <status> <seconds> s <UTC time>" for each
# step run and "<step> skipped (...)" for a step whose inputs failed:
#   archive  src.tar has the given sha256 and commit; unpacked into WORK/src (a copy, never a git working tree); no Cargo
#            configuration outside the tree; LEZ v0.4.1 is 34782113 with nothing changed, untracked or ignored
#   tools    LEZ_TAG=v0.4.1 cli/v040/build.sh src build --features seqnet --bin seqnet-fund --bin seqnet-txs
#            --bin seqnet-chain (the build mode's ferrata, ferrata-relayer and ferrata-gasdrop with them)
#   monitor  LEZ_TAG=v0.4.1 cli/v040/build.sh src monitor-test (monitor/attest's tests on v0.4.1's lee_core), then its
#            release build
#   hosts    lez/scripts/lez-select.sh v0.4.1 in WORK/src, then cargo build --locked --release in
#            lez/updater/sequencer (ferrata-day1, ferrata-updater, as lez/results/v0.4.0/host-binaries.md built v0.4.0's),
#            their sha256s into WORK/host-binaries.sha256 (its format: by file name)
#   stage    the seven binaries into a fresh WORK/tools-v041, their sha256s into WORK/SHA256SUMS
#   tests    NO_HARNESS=1 LEZ_TAG=v0.4.1 cli/v040/build.sh src test --lib --test lez_version --test keys
#   info     the commit (the first line, which the host gate reads), the archive, this script, the toolchain, LEZ,
#            libclang, the environment's names, the machine and the binaries' sha256s, the host binaries' too (fails if
#            any is missing)
#   checks   tests.log: the release-journal test passed by name in the library session, and every session passed;
#            the source built has that test's rc3-bytes assertion; ferrata holds the line `release_burn` prints after
#            writing the journal; `ferrata keys` on Foundry's public test mnemonic prints v0.4.1's typed initial key
# Then WORK/record gets SHA256SUMS, host-binaries.sha256 and logs/ with WORK/src, TOOLS, WORK and the home written
# <src>, <toolchains>, <work> and <home> and trailing blank lines dropped (the committed record is that folder, this
# script and a README, with host-binaries.sha256 committed as lez/results/v0.4.1/host-binaries.sha256); if
# any of those paths is left, or the tree's scripts/scrub_records.py --check-only (with the caller's FERRATA_SCRUB_DENY,
# if set) finds a machine path or a denied name, WORK/record is
# removed and the script exits 1. A failed write of logs/steps.txt fails the run too.
set -uo pipefail
if [ "${1:-}" != --clean-env ]; then
  keep=("PATH=$PATH")
  [ -z "${TOOLS+x}" ] || keep+=("TOOLS=$TOOLS")
  [ -z "${LIBCLANG_PATH+x}" ] || keep+=("LIBCLANG_PATH=$LIBCLANG_PATH")
  [ -z "${FERRATA_SCRUB_DENY+x}" ] || keep+=("FERRATA_SCRUB_DENY=$FERRATA_SCRUB_DENY")
  exec env -i "${keep[@]}" bash "$0" --clean-env "$@"
fi
shift
extra="$(compgen -e | grep -vxE 'PATH|TOOLS|LIBCLANG_PATH|FERRATA_SCRUB_DENY|PWD|OLDPWD|SHLVL|_' | paste -sd ' ')" || true
[ -z "$extra" ] || { echo "the environment holds more than PATH, TOOLS, LIBCLANG_PATH, FERRATA_SCRUB_DENY: $extra" >&2; exit 2; }
SCRUB_DENY="${FERRATA_SCRUB_DENY-}"; HAVE_SCRUB_DENY="${FERRATA_SCRUB_DENY+x}"; unset FERRATA_SCRUB_DENY   # the scrub's only
usage="usage: TOOLS=DIR bash $0 WORK COMMIT ARCHIVE_SHA256"
WORK="$(cd "${1:?$usage}" && pwd -P)" || exit 2
COMMIT="${2:?$usage}"; WANT="${3:?$usage}"
[[ $COMMIT =~ ^[0-9a-f]{40}$ && $WANT =~ ^[0-9a-f]{64}$ ]] || { echo "COMMIT: 40 hex digits, ARCHIVE_SHA256: 64" >&2; exit 2; }
TOOLS="$(cd "${TOOLS:?TOOLS: the home whose .rustup and .cargo/bin hold the toolchains}" && pwd -P)" || exit 2
REAL_HOME="$(getent passwd "$(id -un)" | cut -d: -f6)"
[ -n "$REAL_HOME" ] && [ -d "$REAL_HOME" ] || { echo "no home directory for $(id -un)" >&2; exit 2; }
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
[ -f "$WORK/src.tar" ] || { echo "no $WORK/src.tar" >&2; exit 2; }
export HOME="$WORK/home" CARGO_HOME="$WORK/home/.cargo" RUSTUP_HOME="$TOOLS/.rustup" TMPDIR="$WORK/tmp"
export PATH="$TOOLS/.cargo/bin:$PATH"
export CARGO_BUILD_JOBS=8 RAYON_NUM_THREADS=8 CARGO_TERM_COLOR=never CARGO_INCREMENTAL=0
export LIBCLANG_PATH="${LIBCLANG_PATH:-/usr/lib64}"   # bindgen (librocksdb-sys): the machine's clang-libs
mkdir -p "$TMPDIR" || exit 1
LEZ_V041=347821138182b9daf09b5a8472ef003d959f51b2
LEZ_TAG=v0.4.1   # given to cli/v040/build.sh in every step that builds or tests (its cargo feature: lez-041)
HOSTS=(ferrata-day1 ferrata-updater)   # lez/updater/sequencer
BUILT=(ferrata ferrata-relayer ferrata-gasdrop seqnet-fund seqnet-txs seqnet-chain)   # cli/; attest-monitor: monitor/attest
JOURNAL_TEST=flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it
# The test's assertion of the rc3 build's bytes (f06af1af), as cli/src/flow.rs writes it
ASSERTION='assert_eq!(std::fs::read(&meta).unwrap(), b"{\n  \"journal\": \"0001abff\",\n  \"kind\": \"release\"\n}".to_vec());'
PUBLIC_TEST_SEED="test test test test test test test test test test test junk"   # Foundry's (anvil prints it)
L="$WORK/logs"; T="$WORK/tools-v041"
rm -rf "$L" "$WORK/record" "$T" "$WORK/SHA256SUMS" "$WORK/host-binaries.sha256" && mkdir -p "$L" && : > "$L/steps.txt" || exit 1
failed=()

# note LINE: appends LINE to logs/steps.txt; a failed write is a failure of the run (the record would lack it)
note() { echo "$1" >> "$L/steps.txt" || { echo "cannot write $L/steps.txt" >&2; failed+=(steps.txt); }; }
# step NAME: runs the function NAME in a subshell, its output in logs/NAME.log, and records its exit status
step() {
  local t0 t1 at rc
  t0=$(date +%s) || { failed+=("$1:date"); t0=0; }
  ( "$1" ) > "$L/$1.log" 2>&1; rc=$?
  t1=$(date +%s) && at=$(date -u +%T) || { failed+=("$1:date"); t1=$t0; at=00:00:00; }
  note "$1 exit $rc $(( t1 - t0 )) s $at"
  [ "$rc" -eq 0 ] || failed+=("$1")
}
skip() { note "$1 skipped ($2 failed or was skipped)"; failed+=("$1"); }
passed() { local s; for s; do [[ " ${failed[*]} " != *" $s "* ]] || return 1; done; }

archive() {
  local got
  got=$(sha256sum "$WORK/src.tar" | cut -c1-64) || return 1
  echo "src.tar sha256 $got"; [ "$got" = "$WANT" ] || { echo "not the given $WANT"; return 1; }
  got=$(git get-tar-commit-id < "$WORK/src.tar") || { echo "src.tar names no commit"; return 1; }
  echo "src.tar commit $got"; [ "$got" = "$COMMIT" ] || { echo "not the given $COMMIT"; return 1; }
  rm -rf "$WORK/src" && mkdir "$WORK/src" && tar -xf "$WORK/src.tar" -C "$WORK/src" || return 1
  [ ! -e "$WORK/src/.git" ] || { echo "src is a git working tree"; return 1; }
  local d="$WORK" f
  while :; do   # Cargo reads .cargo/config(.toml) in every folder above where it runs, and in CARGO_HOME
    for f in "$d/.cargo/config" "$d/.cargo/config.toml"; do
      [ ! -e "$f" ] || { echo "a Cargo configuration outside the tree would apply: $f"; return 1; }
    done
    [ "$d" != / ] || break
    d="$(dirname "$d")"
  done
  for f in "$CARGO_HOME/config" "$CARGO_HOME/config.toml"; do
    [ ! -e "$f" ] || { echo "a Cargo configuration outside the tree would apply: $f"; return 1; }
  done
  got=$(git -C "$WORK/upstream/lez-v0.4.1" rev-parse HEAD) || return 1
  echo "LEZ v0.4.1 $got"; [ "$got" = "$LEZ_V041" ] || { echo "not $LEZ_V041"; return 1; }
  got=$(git -C "$WORK/upstream/lez-v0.4.1" status --porcelain --untracked-files=all --ignored) || return 1
  [ -z "$got" ] || { echo "LEZ v0.4.1 has changed, untracked or ignored files:"; echo "$got"; return 1; }
  echo "unpacked into <src>/; LEZ v0.4.1 unchanged"
}
tools() {
  cd "$WORK" && LEZ_TAG="$LEZ_TAG" nice -n 19 src/cli/v040/build.sh src build --features seqnet --bin seqnet-fund \
    --bin seqnet-txs --bin seqnet-chain
}
monitor() {
  cd "$WORK" && LEZ_TAG="$LEZ_TAG" nice -n 19 src/cli/v040/build.sh src monitor-test && cd src/monitor/attest &&
    nice -n 19 cargo build --release --locked
}
hosts() {
  local b sum
  cd "$WORK/src/lez" && nice -n 19 scripts/lez-select.sh "$LEZ_TAG" || return 1
  cd "$WORK/src/lez/updater/sequencer" && nice -n 19 cargo build --locked --release || return 1
  rm -f "$WORK/host-binaries.sha256"
  for b in "${HOSTS[@]}"; do
    [ -f "target/release/$b" ] || { echo "no target/release/$b"; return 1; }
    sum=$(sha256sum "target/release/$b" | cut -c1-64) || return 1
    printf '%s  %s\n' "$sum" "$b" >> "$WORK/host-binaries.sha256" \
      || { echo "cannot write $WORK/host-binaries.sha256"; return 1; }
  done
  cat "$WORK/host-binaries.sha256" || return 1
  [ "$(wc -l < "$WORK/host-binaries.sha256")" -eq 2 ] || { echo "not two host binaries"; return 1; }
}
stage() {
  local b
  rm -rf "$T" && mkdir "$T" || return 1
  for b in "${BUILT[@]}"; do cp "$WORK/src/cli/target/release/$b" "$T/" || return 1; done
  cp "$WORK/src/monitor/attest/target/release/attest-monitor" "$T/" || return 1
  (cd "$WORK" && export LC_ALL=C && sha256sum ./tools-v041/*) > "$WORK/SHA256SUMS" || return 1
  cat "$WORK/SHA256SUMS" || return 1
  [ "$(wc -l < "$WORK/SHA256SUMS")" -eq 7 ] || { echo "not seven binaries"; return 1; }
}
tests() { cd "$WORK" && NO_HARNESS=1 LEZ_TAG="$LEZ_TAG" nice -n 19 src/cli/v040/build.sh src test --lib --test lez_version --test keys; }
info() {
  local rc=0 v w
  echo "commit $COMMIT" || rc=1
  v=$(sha256sum "$WORK/src.tar" | cut -c1-64) && w=$(git get-tar-commit-id < "$WORK/src.tar") &&
    echo "src.tar sha256 $v (git get-tar-commit-id: $w)" || rc=1
  v=$(sha256sum "$SELF" | cut -c1-64) && echo "build.sh sha256 $v" || rc=1
  (cd "$WORK/src/cli" && cargo -V && rustc -V && rustup show active-toolchain) || rc=1
  (cd "$WORK/src/monitor/attest" && v=$(rustc -V) && w=$(rustup show active-toolchain) &&
    echo "monitor/attest: $v, $w") || rc=1
  v=$(git -C "$WORK/upstream/lez-v0.4.1" rev-parse HEAD) && echo "LEZ v0.4.1 $v" || rc=1
  v=$(rpm -q clang-libs) && echo "libclang: $v (LIBCLANG_PATH $LIBCLANG_PATH)" || rc=1
  v=$(compgen -e | LC_ALL=C sort | paste -sd ' ') && echo "environment (names): $v" || rc=1
  echo "CARGO_BUILD_JOBS $CARGO_BUILD_JOBS, nice 19" || rc=1
  uname -srm || rc=1
  v=$(ldd --version 2>&1 | sed -n 1p) && echo "$v" || rc=1
  v=$(nproc) && echo "$v threads" || rc=1
  git --version || rc=1
  (cd "$T" && export LC_ALL=C && sha256sum ./*) || rc=1
  [ -f "$WORK/host-binaries.sha256" ] || { echo "no host-binaries.sha256"; rc=1; }
  cat "$WORK/host-binaries.sha256" || rc=1
  return $rc
}
checks() {
  local rc=0 n out seed
  python3 -I - "$L/tests.log" "$JOURNAL_TEST" <<'PY' || rc=1
import re, sys
log, name = open(sys.argv[1]).read(), sys.argv[2]
# the host gate's reading (deploy/testnet/v040-gates.py, release_journal_problem)
lib = re.search(r"^\s*Running unittests src/lib\.rs[^\n]*\n(.*?)(?=^\s*Running |\Z)", log, re.M | re.S)
ok = lib and re.search(rf"^test {re.escape(name)} \.\.\. ok\s*$", lib.group(1), re.M) \
    and re.search(r"^test result: ok\. [1-9][0-9]* passed; 0 failed;", lib.group(1), re.M)
print(f"{name}: {'passed in the library session' if ok else 'NOT shown passing in the library session'}")
results = re.findall(r"^test result: (\S+) (\d+) passed; (\d+) failed;", log, re.M)
print(f"test sessions: {len(results)} ({', '.join(p + ' passed, ' + f + ' failed' for _, p, f in results)})")
every = len(results) == 3 and all(r == "ok." and f == "0" for r, _, f in results)
print("every session passed" if every else "NOT every one of the three sessions passed")
sys.exit(0 if ok and every else 1)
PY
  python3 -I - "$WORK/src/cli/src/flow.rs" "${JOURNAL_TEST##*::}" "$ASSERTION" <<'PY' || rc=1
import re, sys
src, fn, assertion = open(sys.argv[1]).read(), sys.argv[2], sys.argv[3]
body = re.search(rf"^    fn {re.escape(fn)}\(\) \{{(.*?)^    \}}$", src, re.M | re.S)
ok = body and any(line.strip() == assertion for line in body.group(1).splitlines())
print(f"<src>/cli/src/flow.rs {fn}: {'has' if ok else 'does NOT have'} the rc3-bytes assertion {assertion}")
sys.exit(0 if ok else 1)
PY
  out=$(strings -a "$T/ferrata") || { echo "strings failed"; rc=1; }
  n=$(printf '%s\n' "$out" | grep -c 'its journal written to')
  echo "ferrata: \"its journal written to\" occurs $n time(s)" || rc=1; [ "$n" -ge 1 ] || rc=1
  seed=$(umask 077 && mktemp "$WORK/public-test-seed.XXXXXX") || return 1
  printf '%s\n' "$PUBLIC_TEST_SEED" > "$seed" || rc=1
  out=$("$T/ferrata" --json --seed "$seed" keys --accounts 1); n=$?
  rm -f "$seed" || rc=1
  printf '%s\n' "$out" || rc=1; echo "keys exit $n" || rc=1; [ "$n" -eq 0 ] || rc=1
  python3 -I - "$out" <<'PY' || rc=1
import json, re, sys
r = json.loads(sys.argv[1])["result"]
lez, key = r["lez"], r["public"][0]["initialKey"]
ok = lez == "v0.4.1" and isinstance(key, str) and re.fullmatch(r"00[0-9a-f]{64}", key)
print(f"keys: lez {lez}, public /0 initial key {key}: " + ("v0.4.1's typed key" if ok else "NOT a typed v0.4.1 key"))
sys.exit(0 if ok else 1)
PY
  return $rc
}
record() {
  mkdir -p "$WORK/record/logs" || return 1
  [ ! -f "$WORK/SHA256SUMS" ] || cp "$WORK/SHA256SUMS" "$WORK/record/" || return 1
  [ ! -f "$WORK/host-binaries.sha256" ] || cp "$WORK/host-binaries.sha256" "$WORK/record/" || return 1
  python3 -I - "$WORK" "$TOOLS" "$REAL_HOME" "$L" "$WORK/record/logs" <<'PY' || return 1
import os, re, sys
work, tools, home, logs, out = sys.argv[1:6]
if not all(p.strip("/") for p in (work, tools, home)):
    sys.exit("record: an empty path")
# The longest path first (one may hold another). A path counts where it stands alone: no part of a name before it, and
# after it "/", the end of the line, a character no name goes on with, or a "." that ends a sentence. The home also as
# its real path (WORK and TOOLS are real paths already).
pairs = sorted({(work + "/src", "<src>"), (tools, "<toolchains>"), (work, "<work>"), (home, "<home>"),
                (os.path.realpath(home), "<home>")}, key=lambda pair: (-len(pair[0]), pair[1]))
left = []
for name in sorted(os.listdir(logs)):
    with open(os.path.join(logs, name), encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
    for path, tag in pairs:
        text = re.sub(r"(?<![\w.-])" + re.escape(path) + r"(?=/|$|[^\w.-]|\.(?![\w-]))", tag, text, flags=re.M)
    left += [f"{name}: {tag}'s path is still there" for path, tag in pairs if path in text]
    text = text.rstrip("\n") + "\n" if text.strip() else text   # one newline at the end, no trailing blank lines
    with open(os.path.join(out, name), "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)
if left:
    print("\n".join(left), file=sys.stderr)
sys.exit(1 if left else 0)
PY
  if [ -n "$HAVE_SCRUB_DENY" ]; then   # the caller's deny rule (names kept outside the repository), for this scrub only
    FERRATA_SCRUB_DENY="$SCRUB_DENY" python3 -I "$WORK/src/scripts/scrub_records.py" --check-only "$WORK/record"
  else
    python3 -I "$WORK/src/scripts/scrub_records.py" --check-only "$WORK/record"
  fi
}

step archive
if passed archive; then step tools; else skip tools archive; fi
if passed archive; then step monitor; else skip monitor archive; fi
if passed archive; then step hosts; else skip hosts archive; fi
if passed tools monitor; then step stage; else skip stage "tools or monitor"; fi
if passed archive; then step tests; else skip tests archive; fi
step info
if passed stage tests; then step checks; else skip checks "stage or tests"; fi
if [ ${#failed[@]} -eq 0 ]; then note "ALL PASSED"; else note "FAILED: ${failed[*]}"; fi
record || { rm -rf "$WORK/record"; echo "no record: $WORK/record could not be written clean" >&2; exit 1; }
[ ${#failed[@]} -eq 0 ] && [ "$(tail -n 1 "$L/steps.txt")" = "ALL PASSED" ]
