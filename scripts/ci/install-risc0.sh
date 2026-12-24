#!/usr/bin/env bash
# RISC Zero's toolchains for CI, with rzup (https://risczero.com/install): in ~/.risc0, cargo-risczero and r0vm
# 3.2.0 (the hosts of bridge/, checkpoint/ and gpu-prover/: the first release whose proofs cannot be forged,
# docs/decisions/0070-risc-zero-3-2-verifier.md) and 3.1.0, guest Rust 1.88.0 and C++ 2024.1.5 (the guests of bridge/
# and checkpoint/, which stay on risc0-zkvm 3.1.0: their image ids do not depend on the prover's version); in $RISC0_HOME_LEZ (default ~/risc0-home-lez),
# cargo-risczero and r0vm 3.0.5 (LEZ's version up to v0.4.0-rc3) and 3.1.0 (LEZ v0.4.0's) with guest Rust 1.91.1, the version of
# LEZ's own guest builds (lez/RESULTS.md §8), kept apart so that it does not change ~/.risc0's default. Installs only what is missing: the CI job restores both
# homes from its cache first.
# rzup reads GitHub's releases through GitHub's API: unauthenticated, 60 requests an hour per address, which shared
# runners exhaust ("API rate limit exceeded", 23 November 2026). rzup sends GITHUB_TOKEN when it is set (rzup 0.5.2,
# src/env.rs), and the workflows pass the job's own read-only token; each download is also retried with backoff.
set -euo pipefail
export PATH="$HOME/.risc0/bin:$PATH"
lez_home="${RISC0_HOME_LEZ:-$HOME/risc0-home-lez}"
retry() { # a rate limit or a dropped download passes: up to five tries, 15 s doubling between them
  local n=1 wait=15
  until "$@"; do
    [ "$n" -ge 5 ] && { echo "install-risc0.sh: $* failed $n times" >&2; return 1; }
    echo "install-risc0.sh: $* failed (try $n of 5); again in ${wait}s" >&2
    sleep "$wait"
    n=$((n + 1)) wait=$((wait * 2))
  done
}
command -v rzup > /dev/null || retry bash -c 'curl -sSfL https://risczero.com/install | bash'
need() { # home component version: rzup installs it unless that version is there. rzup keeps toolchains in
  # toolchains/, cargo-risczero in extensions/, and r0vm inside cargo-risczero's extension (no directory of its own).
  # Each place is tested on its own: an unmatched pattern stays literal and does not exist.
  local d
  for d in "$1"/toolchains/v"$3"-"$2"-* "$1"/extensions/v"$3"-"$2"-* "$1"/extensions/v"$3"-cargo-risczero-*/"$2"; do
    [ -e "$d" ] && return 0
  done
  retry env RISC0_HOME="$1" rzup install "$2" "$3"
}
mkdir -p "$HOME/.risc0" "$lez_home"
need "$HOME/.risc0" cargo-risczero 3.1.0
need "$HOME/.risc0" r0vm 3.1.0
need "$HOME/.risc0" cargo-risczero 3.2.0
need "$HOME/.risc0" r0vm 3.2.0
# LEZ v0.4.0 (lez/scripts/lez-select.sh v0.4.0, job `lez-040`) is on RISC Zero 3.1.0 (LEZ #1124) with the same guest
# Rust 1.91.1: its r0vm too, beside 3.0.5 (risc0-zkvm finds the r0vm of its own version in the home). Installed
# before 3.0.5, so that rzup's shims in ~/.cargo/bin point where they did before (at the last version installed).
need "$lez_home" cargo-risczero 3.1.0
need "$lez_home" r0vm 3.1.0
need "$lez_home" cargo-risczero 3.0.5
need "$lez_home" r0vm 3.0.5
for home in "$HOME/.risc0" "$lez_home"; do
  need "$home" cpp 2024.1.5
done
need "$HOME/.risc0" rust 1.88.0
need "$lez_home" rust 1.91.1
for home in "$HOME/.risc0" "$lez_home"; do echo "$home:"; (cd "$home" && ls -d toolchains/* extensions/*/*); done
