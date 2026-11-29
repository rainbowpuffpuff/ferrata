#!/usr/bin/env bash
# The desktop runners: the owner's self-hosted runners (labels self-hosted, Linux, X64, pc; three runners on one Fedora
# desktop, under one unprivileged user, each working one job at a time). The heavy jobs that set a run's length run
# there when the repository variable FERRATA_DESKTOP_RUNNERS is 1, on the owner's repository, for a push, a scheduled
# run or a manual one by the owner; never for a pull request, and not for a manual run with the input `hosted` set (the
# run of record). Elsewhere they run on GitHub's runners as before (.github/workflows/ci.yml's header says which jobs).
# A pull request runs the workflows as its branch writes them, so the condition in them cannot stop a fork's own
# runs-on: the repository's approval of outside contributors' runs does, and the runners' job-started hook
# (scripts/ci/desktop-job-started.sh) refuses any job but those.
#
#   scripts/ci/desktop.sh prepare      The desktop's first step after the checkout. actions/checkout keeps the tree's
#                                      files there (clean: false) so that cargo's builds carry over from job to job;
#                                      this removes everything else an earlier job left, checks the system tools
#                                      (failing with the exact `dnf install` line), installs the toolchains, and gives
#                                      the job the runner's build parallelism.
#   scripts/ci/desktop.sh isolate CMD  Runs CMD in namespaces of its own on the desktop: a network namespace (pasta: a
#                                      loopback of its own, the internet through user-mode NAT, no port forwarded either
#                                      way, the host's loopback not reachable through the gateway address), a process
#                                      namespace (CMD sees and signals only its own processes; all of them end with it)
#                                      and a user namespace mapping the runner's own user back. So the sequencers, nodes
#                                      and anvil that the jobs start on fixed loopback ports (3040, 18080, 18545-18547,
#                                      ...) never meet another job's or anything else the desktop runs, and no job
#                                      reaches or kills another's. On a GitHub-hosted runner (one job per machine) CMD
#                                      runs as it is.
#
# What `prepare` keeps between jobs, and only that: directories named `target` or `target-*` (cargo's target
# directories, in the checkout, in tmp/ beside it and in the upstream clones) and, in tmp/, `xdg-cache` (what LEZ's and
# Logos Blockchain's build scripts download at build time; cargo runs a build script again only when it rebuilds it, so
# it stays with the targets). Removed: every other file that is not committed, in the checkout (.scratch/ whole, records
# under e2e/runs/, vault/lib and vault/out, ...), in tmp/ beside it (bundles, tools, copies of the tree, logs, run
# directories) and in the upstream clones (reset to their commit); and in the kept target directories the guest
# programs' binaries (riscv-guest/**/riscv32im-risc0-zkvm-elf/release/*: risc0-build links them again on every build
# that includes them, so a binary a renamed guest or an older layout left is not there for a script's `find`). So no
# record, bundle, tool or other output of an earlier job is there to be checked; what cargo builds again or reuses, it
# decides from the sources (git writes every file a new commit changes with the current time). The toolchains (rustup's
# in a home per runner, RISC Zero's two homes, the checked native archives) stay: each is installed only when missing and
# checked by the scripts that use it.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
BESIDE="$(cd "$REPO/.." && pwd)"
die() { echo "desktop.sh: $*" >&2; exit 1; }
on_desktop() { [ "${RUNNER_ENVIRONMENT:-}" = self-hosted ]; }

check_tools() {
  local miss=() pkgs=() c
  # command:package (Fedora). The jobs' steps install these on GitHub's Ubuntu image (apt-get) or find them there.
  for c in git:git curl:curl python3:python3 gcc:gcc g++:gcc-c++ make:make cmake:cmake clang:clang \
           protoc:protobuf-compiler pkg-config:pkgconf-pkg-config perl:perl-core zstd:zstd xz:xz tar:tar jq:jq bc:bc \
           ss:iproute pkill:procps-ng flock:util-linux unshare:util-linux setsid:util-linux pasta:passt; do
    command -v "${c%%:*}" > /dev/null 2>&1 || { miss+=("${c%%:*}"); pkgs+=("${c#*:}"); }
  done
  # Libraries: libpcsclite (LEZ's wallet crates), OpenSSL's headers (openssl-sys), libclang (bindgen: RocksDB and the
  # Logos Blockchain crates), the Perl modules OpenSSL's own build reads.
  command -v pkg-config > /dev/null 2>&1 && ! pkg-config --exists libpcsclite && { miss+=(libpcsclite); pkgs+=(pcsc-lite-devel); }
  command -v pkg-config > /dev/null 2>&1 && ! pkg-config --exists openssl && { miss+=(openssl); pkgs+=(openssl-devel); }
  if [ -z "${LIBCLANG_PATH:-}" ] && [ ! -e /usr/lib64/libclang.so ] && [ ! -e /usr/lib/libclang.so ]; then
    miss+=(libclang.so); pkgs+=(clang-devel)
  fi
  perl -MFindBin -MIPC::Cmd -MFile::Compare -MFile::Copy -MTime::Piece -e1 2> /dev/null || { miss+=("perl modules"); pkgs+=(perl-core); }
  if [ "${#miss[@]}" -gt 0 ]; then
    echo "desktop.sh: missing on this runner: ${miss[*]}" >&2
    echo "desktop.sh: the owner installs them with: sudo dnf install -y $(printf '%s\n' "${pkgs[@]}" | sort -u | tr '\n' ' ')" >&2
    return 1
  fi
  [ -f /usr/include/google/protobuf/descriptor.proto ] \
    || echo "desktop.sh: note: no /usr/include/google/protobuf/*.proto (protobuf-devel); a build that imports them fails"
}

# Everything below DIR but the kept directories (the header; with `all`, none kept); DIR itself stays.
prune() {
  python3 -I - "$1" "${2:-}" <<'EOF'
import os, sys
everything = sys.argv[2] == "all"
def keep(name):
    return not everything and (name == "target" or name.startswith("target-") or name == "xdg-cache")
def prune(d):
    """Removes every entry of d but the kept directories; True when d still holds one."""
    held = False
    for e in os.scandir(d):
        if e.is_dir(follow_symlinks=False):
            if keep(e.name) or prune(e.path):
                held = True
            else:
                os.rmdir(e.path)
        else:
            os.unlink(e.path)
    return held
prune(sys.argv[1])
EOF
}

free_gb() { df -P -BG "$BESIDE" | awk 'NR == 2 {sub("G", "", $4); print $4}'; }

prepare() {
  on_desktop || die "prepare is for the desktop runners (RUNNER_ENVIRONMENT=self-hosted)"
  echo "runner: $(nproc) CPUs, CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-unset}, $(free -g | awk '/^Mem:/ {print $2 " GB memory, " $7 " GB available"}')"
  # 1. What an earlier job left (the header).
  local keep=(-e target/ -e 'target-*/') d roots=()
  git -C "$REPO" reset -q --hard HEAD
  rm -rf "$REPO/.scratch"  # the scripts' scratch (a bundle unpacked there holds an xdg-cache/, ...): none of it is kept
  git -C "$REPO" clean -ffdxq "${keep[@]}"
  for d in "$BESIDE"/upstream/*/; do
    [ -d "$d" ] || continue
    d="${d%/}"
    # A clone a cancelled job left half made (no commit checked out): removed, scripts/fetch-upstream.sh clones it anew.
    if ! git -C "$d" rev-parse -q --verify HEAD > /dev/null 2>&1; then rm -rf "$d"; continue; fi
    git -C "$d" reset -q --hard HEAD
    git -C "$d" clean -ffdxq "${keep[@]}"
  done
  if [ -d "$BESIDE/tmp" ]; then prune "$BESIDE/tmp"; fi
  for d in "$REPO" "$BESIDE/tmp" "$BESIDE/upstream"; do [ -d "$d" ] && roots+=("$d"); done
  find "${roots[@]}" -type f -path '*/riscv-guest/*/riscv32im-risc0-zkvm-elf/release/*' \
    ! -path '*/riscv32im-risc0-zkvm-elf/release/*/*' -delete
  local left
  left="$(git -C "$REPO" status --porcelain --ignored | grep -v -E '^!! (.*/)?(target|target-[^/]*)/$' || true)"
  [ -z "$left" ] || { echo "$left" >&2; die "the checkout still holds files no commit has"; }
  # 2. The system tools.
  check_tools || exit 1
  # 3. Disk: a job's builds take 20 to 30 GB the first time on a runner. Short of 60 GB, this runner's kept builds go
  #    (the job then builds from nothing); short of 40 GB after that, the owner frees space.
  echo "disk: $(free_gb) GB free beside the checkout"
  if [ "$(free_gb)" -lt 60 ]; then
    echo "desktop.sh: under 60 GB free: this runner's kept builds are removed"
    git -C "$REPO" clean -ffdxq
    for d in "$BESIDE"/upstream/*/; do [ -d "$d" ] && git -C "$d" clean -ffdxq; done
    if [ -d "$BESIDE/tmp" ]; then prune "$BESIDE/tmp" all; fi
    echo "disk: $(free_gb) GB free beside the checkout"
  fi
  [ "$(free_gb)" -ge 40 ] || die "under 40 GB free beside the checkout ($BESIDE) with no build kept: the owner frees space"
  # 4. The toolchains. rustup's in a home of the runner's own (RUSTUP_HOME below the user's cache, for every later
  #    step too): builds install the toolchains their rust-toolchain.toml names when they meet one (the Logos Blockchain
  #    node's, for one), and two runners doing that at once in one home break each other's download (seen on 29
  #    November 2026: "could not rename 'downloaded' file"); no self-update, which would replace the rustup that the
  #    other runners run. rustup itself and RISC Zero's two homes are the user's, shared: installed one job at a time
  #    under a lock, each only when missing.
  mkdir -p "$HOME/.cache/ferrata-ci"
  export RUSTUP_HOME="$HOME/.cache/ferrata-ci/rustup-${RUNNER_NAME//[^A-Za-z0-9_.-]/_}"
  echo "RUSTUP_HOME=$RUSTUP_HOME" >> "$GITHUB_ENV"
  export PATH="$HOME/.cargo/bin:$PATH"
  (
    flock 9
    if ! command -v rustup > /dev/null; then
      curl --proto '=https' --tlsv1.2 --retry 10 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --default-toolchain none --profile minimal
    fi
    "$REPO/scripts/ci/install-risc0.sh"
  ) 9> "$HOME/.cache/ferrata-ci/toolchains.lock"
  rustup set auto-self-update disable
  rustup toolchain install 1.93.0 1.98.1 --profile minimal --no-self-update
  echo "$HOME/.cargo/bin" >> "$GITHUB_PATH"
  # 5. The runner's build parallelism (CARGO_BUILD_JOBS, its .env) for the live scripts' builds too, which otherwise
  #    use one job per CPU, up to 16 (FERRATA_LIVE_JOBS in scripts/ci/sequencer-attest.sh and sequencer-roundtrip.sh).
  echo "FERRATA_LIVE_JOBS=${CARGO_BUILD_JOBS:-6}" >> "$GITHUB_ENV"
  # 6. The v0.4.0 round trip's copy of the tree and its builds (cli/v040/ci-roundtrip.sh tools) beside the checkout, not
  #    in the job's temporary directory, so that their target directories are kept too (the copy itself is made anew).
  echo "CI_ROUNDTRIP_WORK=$BESIDE/tmp/v040-ci" >> "$GITHUB_ENV"
}

case "${1:-}" in
  prepare) prepare ;;
  isolate)
    shift
    [ "$#" -gt 0 ] || die "usage: scripts/ci/desktop.sh isolate CMD [ARG...]"
    on_desktop || exec "$@"
    exec pasta --config-net --quiet --no-map-gw -t none -u none -T none -U none -- \
      unshare --user --map-user="$(id -u)" --map-group="$(id -g)" --pid --fork --mount-proc -- "$@" ;;
  *) die "usage: scripts/ci/desktop.sh prepare | isolate CMD [ARG...]" ;;
esac
