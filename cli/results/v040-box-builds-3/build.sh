#!/usr/bin/env bash
# The v0.4.0 clients (the seven tools of cli/results/v040-box-builds-2) from one commit's tree, every step's exit status
# recorded: the script exits non-zero, and logs/steps.txt ends in FAILED instead of ALL PASSED, when any step fails or
# is skipped (review k29 L-2 against build-2's script, which went on past failures and exited 0).
#
#   TOOLS=DIR build.sh WORK COMMIT ARCHIVE_SHA256
#
#   WORK            a new folder holding src.tar (`git archive COMMIT` of this repository) and upstream/lez-v0.4.0 (LEZ
#                   v0.4.0 at a255b42c, as scripts/fetch-upstream.sh clones it); the build's own HOME and CARGO_HOME are
#                   WORK/home (its registry may be seeded beforehand)
#   COMMIT          the commit src.tar was made from (its pax header names it: `git get-tar-commit-id`)
#   ARCHIVE_SHA256  src.tar's sha256 where it was made
#   TOOLS           a home whose .rustup and .cargo/bin hold the toolchains (Rust 1.98.1, cli/rust-toolchain.toml),
#                   used read-only
#
# Steps, each logged in logs/<step>.log; logs/steps.txt has "<step> exit <status> <seconds> s <UTC time>" for each
# step run and "<step> skipped (...)" for a step whose inputs failed:
#   archive  src.tar has the given sha256 and commit; unpacked into WORK/src (a copy, never a git working tree);
#            LEZ v0.4.0 is a255b42c with nothing changed
#   tools    cli/v040/build.sh src build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain
#            (the build mode's ferrata, ferrata-relayer and ferrata-gasdrop with them)
#   monitor  cli/v040/build.sh src monitor-test (monitor/attest's tests on v0.4.0's lee_core), then its release build
#   stage    the seven binaries into a fresh WORK/tools-v040, their sha256s into WORK/SHA256SUMS
#   tests    NO_HARNESS=1 cli/v040/build.sh src test --lib --test lez_version --test keys
#   info     the commit (the first line, which the host gate reads), the archive, this script, the toolchain, LEZ,
#            libclang, the machine and the binaries' sha256s
#   checks   tests.log: the release-journal test passed by name in the library session, and every session passed;
#            the source built has that test's rc3-bytes assertion; ferrata holds the line `release_burn` prints after
#            writing the journal; `ferrata keys` on Foundry's public test mnemonic prints v0.4.0's typed initial key
# Then WORK/record gets SHA256SUMS and logs/ with WORK/src, TOOLS, WORK and the home written <src>, <toolchains>,
# <work> and <home> (the committed record is that folder, this script and a README).
set -uo pipefail
usage="usage: TOOLS=DIR $0 WORK COMMIT ARCHIVE_SHA256"
WORK="$(cd "${1:?$usage}" && pwd)" || exit 2
COMMIT="${2:?$usage}"; WANT="${3:?$usage}"
[[ $COMMIT =~ ^[0-9a-f]{40}$ && $WANT =~ ^[0-9a-f]{64}$ ]] || { echo "COMMIT: 40 hex digits, ARCHIVE_SHA256: 64" >&2; exit 2; }
TOOLS="$(cd "${TOOLS:?TOOLS: the home whose .rustup and .cargo/bin hold the toolchains}" && pwd)" || exit 2
REAL_HOME="$(getent passwd "$(id -un)" | cut -d: -f6)"
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
export HOME="$WORK/home" CARGO_HOME="$WORK/home/.cargo" RUSTUP_HOME="$TOOLS/.rustup"
export PATH="$TOOLS/.cargo/bin:$PATH"
export CARGO_BUILD_JOBS=8 RAYON_NUM_THREADS=8 CARGO_TERM_COLOR=never CARGO_INCREMENTAL=0
export LIBCLANG_PATH="${LIBCLANG_PATH:-/usr/lib64}"   # bindgen (librocksdb-sys): the machine's clang-libs
unset RISC0_DEV_MODE RISC0_HOME
LEZ_V040=a255b42c0fc80d1cb219454a3a1f5ec3b5d92115
BUILT=(ferrata ferrata-relayer ferrata-gasdrop seqnet-fund seqnet-txs seqnet-chain)   # cli/; attest-monitor: monitor/attest
JOURNAL_TEST=flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it
# The test's assertion of the rc3 build's bytes (f06af1af), as cli/src/flow.rs writes it
ASSERTION='assert_eq!(std::fs::read(&meta).unwrap(), b"{\n  \"journal\": \"0001abff\",\n  \"kind\": \"release\"\n}".to_vec());'
PUBLIC_TEST_SEED="test test test test test test test test test test test junk"   # Foundry's (anvil prints it)
L="$WORK/logs"; T="$WORK/tools-v040"
rm -rf "$L" "$WORK/record" "$T" "$WORK/SHA256SUMS" && mkdir -p "$L" && : > "$L/steps.txt" || exit 1
failed=()

# step NAME: runs the function NAME in a subshell, its output in logs/NAME.log, and records its exit status
step() {
  local t0 rc; t0=$(date +%s)
  ( "$1" ) > "$L/$1.log" 2>&1; rc=$?
  echo "$1 exit $rc $(( $(date +%s) - t0 )) s $(date -u +%T)" >> "$L/steps.txt"
  [ "$rc" -eq 0 ] || failed+=("$1")
}
skip() { echo "$1 skipped ($2 failed or was skipped)" >> "$L/steps.txt"; failed+=("$1"); }
passed() { local s; for s; do [[ " ${failed[*]} " != *" $s "* ]] || return 1; done; }

archive() {
  local got
  got=$(sha256sum "$WORK/src.tar" | cut -c1-64) || return 1
  echo "src.tar sha256 $got"; [ "$got" = "$WANT" ] || { echo "not the given $WANT"; return 1; }
  got=$(git get-tar-commit-id < "$WORK/src.tar") || { echo "src.tar names no commit"; return 1; }
  echo "src.tar commit $got"; [ "$got" = "$COMMIT" ] || { echo "not the given $COMMIT"; return 1; }
  rm -rf "$WORK/src" && mkdir "$WORK/src" && tar -xf "$WORK/src.tar" -C "$WORK/src" || return 1
  [ ! -e "$WORK/src/.git" ] || { echo "src is a git working tree"; return 1; }
  got=$(git -C "$WORK/upstream/lez-v0.4.0" rev-parse HEAD) || return 1
  echo "LEZ v0.4.0 $got"; [ "$got" = "$LEZ_V040" ] || { echo "not $LEZ_V040"; return 1; }
  got=$(git -C "$WORK/upstream/lez-v0.4.0" status --porcelain --untracked-files=all) || return 1
  [ -z "$got" ] || { echo "LEZ v0.4.0 has changes:"; echo "$got"; return 1; }
  echo "unpacked into <src>/; LEZ v0.4.0 unchanged"
}
tools() {
  cd "$WORK" && nice -n 19 src/cli/v040/build.sh src build --features seqnet --bin seqnet-fund --bin seqnet-txs \
    --bin seqnet-chain
}
monitor() {
  cd "$WORK" && nice -n 19 src/cli/v040/build.sh src monitor-test && cd src/monitor/attest &&
    nice -n 19 cargo build --release --locked
}
stage() {
  local b
  rm -rf "$T" && mkdir "$T" || return 1
  for b in "${BUILT[@]}"; do cp "$WORK/src/cli/target/release/$b" "$T/" || return 1; done
  cp "$WORK/src/monitor/attest/target/release/attest-monitor" "$T/" || return 1
  (cd "$WORK" && LC_ALL=C sha256sum ./tools-v040/*) > "$WORK/SHA256SUMS" || return 1
  cat "$WORK/SHA256SUMS"
  [ "$(wc -l < "$WORK/SHA256SUMS")" -eq 7 ] || { echo "not seven binaries"; return 1; }
}
tests() { cd "$WORK" && NO_HARNESS=1 nice -n 19 src/cli/v040/build.sh src test --lib --test lez_version --test keys; }
info() {
  echo "commit $COMMIT"
  echo "src.tar sha256 $(sha256sum "$WORK/src.tar" | cut -c1-64) (git get-tar-commit-id: $(git get-tar-commit-id < "$WORK/src.tar"))"
  echo "build.sh sha256 $(sha256sum "$SELF" | cut -c1-64)"
  (cd "$WORK/src/cli" && cargo -V && rustc -V && rustup show active-toolchain)
  (cd "$WORK/src/monitor/attest" && echo "monitor/attest: $(rustc -V), $(rustup show active-toolchain)")
  echo "LEZ v0.4.0 $(git -C "$WORK/upstream/lez-v0.4.0" rev-parse HEAD)"
  echo "libclang: $(rpm -q clang-libs 2>&1) (LIBCLANG_PATH $LIBCLANG_PATH)"
  echo "CARGO_BUILD_JOBS $CARGO_BUILD_JOBS, nice 19"
  uname -srm; ldd --version 2>&1 | sed -n 1p; echo "$(nproc) threads"; git --version
  (cd "$T" && LC_ALL=C sha256sum ./*)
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
  n=$(strings -a "$T/ferrata" | grep -c 'its journal written to')
  echo "ferrata: \"its journal written to\" occurs $n time(s)"; [ "$n" -ge 1 ] || rc=1
  seed=$(umask 077 && mktemp "$WORK/public-test-seed.XXXXXX") || return 1
  printf '%s\n' "$PUBLIC_TEST_SEED" > "$seed"
  out=$("$T/ferrata" --json --seed "$seed" keys --accounts 1); n=$?
  rm -f "$seed"
  printf '%s\n' "$out"; echo "keys exit $n"; [ "$n" -eq 0 ] || rc=1
  python3 -I - "$out" <<'PY' || rc=1
import json, re, sys
r = json.loads(sys.argv[1])["result"]
lez, key = r["lez"], r["public"][0]["initialKey"]
ok = lez == "v0.4.0" and isinstance(key, str) and re.fullmatch(r"00[0-9a-f]{64}", key)
print(f"keys: lez {lez}, public /0 initial key {key}: " + ("v0.4.0's typed key" if ok else "NOT a typed v0.4.0 key"))
sys.exit(0 if ok else 1)
PY
  return $rc
}
record() {
  mkdir -p "$WORK/record/logs" || return 1
  [ ! -f "$WORK/SHA256SUMS" ] || cp "$WORK/SHA256SUMS" "$WORK/record/" || return 1
  python3 -I - "$WORK" "$TOOLS" "$REAL_HOME" "$L" "$WORK/record/logs" <<'PY'
import os, re, sys
work, tools, home, logs, out = sys.argv[1:6]
pairs = [(work + "/src", "<src>"), (tools, "<toolchains>"), (work, "<work>"), (home, "<home>")]
for name in sorted(os.listdir(logs)):
    with open(os.path.join(logs, name), encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
    for path, tag in pairs:   # a path, then / or a character no path name of these continues with
        text = re.sub(re.escape(path) + r"(?=/|[^\w.-]|$)", tag, text, flags=re.M)
    with open(os.path.join(out, name), "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)
PY
}

step archive
if passed archive; then step tools; else skip tools archive; fi
if passed archive; then step monitor; else skip monitor archive; fi
if passed tools monitor; then step stage; else skip stage "tools or monitor"; fi
if passed archive; then step tests; else skip tests archive; fi
step info
if passed stage tests; then step checks; else skip checks "stage or tests"; fi
if [ ${#failed[@]} -eq 0 ]; then echo "ALL PASSED" >> "$L/steps.txt"; else echo "FAILED: ${failed[*]}" >> "$L/steps.txt"; fi
record || { echo "could not write $WORK/record" >&2; exit 1; }
[ ${#failed[@]} -eq 0 ]
