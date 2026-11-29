# Logos Core's `lez_core` built with Nix at its pins, on a 20-core desktop (29 November 2026)

**Where:** a 20-core desktop (Fedora 45, 125 GB), Determinate Nix 3.24.3 (Nix 2.35.6, multi-user daemon, sandbox on,
substituters cache.nixos.org only: the flakes' own caches are not trusted there, so everything else was built from
source). **What:** `e2e/seqnet/run.sh build-lezcore all` at this branch (`NIX_CORES=16`, so `nix build --cores 16
--max-jobs 2 -L`), three times; every step's full output in its log. No chain was used and nothing was sent anywhere.

`lez_core` = logos-blockchain/logos-execution-zone-module at **`cc73ebf`** (as on 14 November:
[`../lez-core-v04-2026-11-14/`](../lez-core-v04-2026-11-14/README.md)), whose `flake.lock` pins LEZ **v0.4.0-rc1
`1806e873`** and logos-module-builder `5f74cdb`; patched with
[`../../patches/lez_core-cc73ebf-authorizes-public-pda.patch`](../../patches/lez_core-cc73ebf-authorizes-public-pda.patch).
No pin was changed.

## Attempt 1: `lez_core` fails on a dead download (18:30-18:47Z)

| step | result | seconds |
|---|---|---:|
| `lez_core` as merged (`github:…/cc73ebf#lgx`) | **failed** | 247 |
| the patched source (clone, `git apply`) | ok | 7 |
| the patched `lez_core` (`path:…#lgx`) | **failed** (the same input) | 32 |
| its unit tests as merged (`#unit-tests`: mocks of LEZ's wallet FFI, no `core_ffi`) | **60 passed** | 33 |
| its unit tests patched | **64 passed** | 8 |
| `ferrata_bridge_module` through `modules/scripts/check.sh` (native tests and calls, the dev `.lgx`, logosctl `66d098d`) | ok, 0 step and 0 check failures | 678 |

The failure ([`build/attempt-1-failure.txt`](build/attempt-1-failure.txt): the lines of the full log
[`build/logs/attempt-1-lez_core-upstream.log.gz`](build/logs/attempt-1-lez_core-upstream.log.gz) that name it):
`logos-execution-zone-core-ffi` (LEZ's `core_ffi`) has a fixed-output input, `744b999f…d8849.zip`: RISC Zero's
recursion circuit for `risc0-circuit-recursion` 4.0.4 (RISC Zero 3.0.5), which LEZ v0.4.0-rc1's flake downloads from
`https://risc0-artifacts.s3.us-west-2.amazonaws.com/zkr/744b999f….zip`. That URL answered **HTTP 403** four times
(`curl: (22)`), then `cannot download … from any mirror`, and `core_ffi`, the module and its package failed with
"1 dependency failed". The same URL still answers 403 (three checks between 18:35Z and 19:01Z,
[`build/risc0-zkr.txt`](build/risc0-zkr.txt)).

That is the derivation the 27 November build on the build box stopped in (`logos-execution-zone-core-ffi`, row U.9
and the t-mod report), whose log was not kept: this record's cause fits it, but does not prove it was the same. It is not
LEZ v0.4.0's Nix failure (upstream #1159: the recursion crate 4.1.0 has no `build.rs` to read the hash from); 4.0.4's
`build.rs` is there, and pins the same hash and the same URL.

## The fix, at the smallest place: the same bytes from RISC Zero's repository

The zip is in RISC Zero's own repository at tag `v3.0.5` (Git LFS, `risc0/circuit/recursion/src/recursion_zkr.zip`):
59,768,781 bytes with sha256 **`744b999f0a35b3c86753311c7efb2a0054be21727095cf105af6ee7d3f4d8849`**, the hash the
crate and the flake pin. `build-lezcore` now fetches it from there, checks that hash, and adds it to the store with
`nix-store --add-fixed sha256`, which gives exactly the fixed-output derivation's own output path
(`/nix/store/2dd045zd…-744b999f….zip`, `nix-store --verify-path` ok); Nix then builds `core_ffi` without the dead
URL (`e2e/seqnet/run.sh`, `seed_zkr`, step `risc0-zkr`). Nothing in the store was edited, no pin or flake changed.

## Attempt 2: `lez_core` builds (18:48-18:57Z); attempt 3 completes the harness's own steps (18:58-18:59Z)

| step | result | seconds |
|---|---|---:|
| `risc0-zkr` (the zip added as above) | ok | 0 |
| `lez_core` as merged | **ok** | 431 |
| the patched source | ok | 7 |
| the patched `lez_core` | **ok** | 19 |
| `ferrata_bridge_module` through `check.sh` | ok, 0 step and 0 check failures | 52 |

The build of `lez_core` as merged: 1,695 derivations, among them 1,147 crates compiled one by one (crane); `core_ffi`'s
own `cargo build` finished in 40.79 s ([`build/logs/attempt-2-lez_core-upstream.log.gz`](build/logs/attempt-2-lez_core-upstream.log.gz)).
After the builds the harness stopped on removing a copy of a store path that kept its read-only modes (a user who is
not root; fixed in `d35c9c64`); attempt 3 ran only `risc0-zkr` and `check.sh` again (67 s, every output existing) and
wrote the hashes. Every step line: [`build/steps.txt`](build/steps.txt).

| package | sha256 (`build/lgx-and-logosctl.txt`) | 14 November (the build box) |
|---|---|---|
| `lez_core` as merged | `726426c2fbe63528a0778314670d94b8320f7cd5e16ab0171e60ec4621559719` | `56a4ec0b…` |
| `lez_core` patched | `6b898abb062eaab1eb425ef7a5f6abbebe36174f222b97c85eb28a89f9c2c751` | `df272fd3…` |
| `ferrata_bridge_module` (this branch at `d35c9c64`) | `11e64b39a4cf471f1ef4a6bbefbfdcbe1353ca6d25171a0761179f51a3d801e3` | `a6385ff0…` (another tree) |
| logosctl | `pre-release-66d098d` | the same |

The `lez_core` packages differ from 14 November's: built by another Nix (2.35.6) on another machine, and the
14 November files are not kept here, so the difference is not traced (the packages' store paths are in
[`build/store-paths.txt`](build/store-paths.txt)). The unit-test counts equal 14 November's: 60 and 64
([`build/lez_core-unit-tests-upstream.txt`](build/lez_core-unit-tests-upstream.txt),
[`build/lez_core-unit-tests-patched.txt`](build/lez_core-unit-tests-patched.txt)). `ferrata_bridge_module`'s package
records the commit it was staged from (`modules/scripts/stage.py`), so it changes with every commit (attempt 1's, at
`91e5745b`, was `38084698…`).

## Attempt 4: with the second patch, `close` (19:16-19:30Z, for U.9)

The first live run of U.9's scenario Z with these packages
([`e2e/runs/endpoints-lezcore-1/`](../../../e2e/runs/endpoints-lezcore-1/README.md)) was refused at every switch:
`lez_core` `cc73ebf` answers `open` with InternalError (99, "open: wallet is already open") while a wallet is open,
and has no way to close one, so the module's switch (open the session's wallet again on a copy of its config naming
the new sequencer) could never take. [`../../patches/lez_core-cc73ebf-close.patch`](../../patches/lez_core-cc73ebf-close.patch)
adds `close()` (LEZ's `wallet_ffi_destroy`, as `lez_core`'s destructor does) and two unit tests;
`build-lezcore` applies both patches in name order. Built by the harness itself
(`SEQNET_TMP=<the endpoint harness's directory> e2e/seqnet/run.sh build-lezcore rest`, steps prefixed "attempt 4" to
"attempt 7" in [`build/steps.txt`](build/steps.txt)):

| step | result | seconds |
|---|---|---:|
| the source with both patches ([`build/lez_core-patched-close-source.txt`](build/lez_core-patched-close-source.txt)) | ok | 8 |
| `lez_core` with both patches | **ok** | 23 |
| its unit tests | **66 passed** ([`build/lez_core-unit-tests-patched-close.txt`](build/lez_core-unit-tests-patched-close.txt)) | 9 |
| the same tests with `close` leaving the wallet's handle set (a mutation, built once beside) | 65 passed, **1 failed**: the new test ([`build/lez_core-unit-tests-close-mutated.txt`](build/lez_core-unit-tests-close-mutated.txt)) | |
| `check.sh` at `d1d1c5c4`: the module's native tests | **failed**: one expectation of the endpoint test, the wording of a refusal (fixed in `fbb92b08`) | 15 |
| `check.sh` at `fbb92b08`, `e3e1c38e`, then `21f9edbd` | ok, 0 step and 0 check failures | 62, 55, 75 |

`lez_core` with both patches: sha256 **`cd2c8199ab1f2be31bb1646ed120e0a173b1f588d6a82ffd2ea4f37fd805b5c8`**; the module
at `21f9edbd`: `2a553f7f7f55d8f942de1e86200e16de8956c9dd650f31be39176659dbdaedb5` (`check.sh`, 75 s)
([`build/lgx-and-logosctl.txt`](build/lgx-and-logosctl.txt); its full log
[`build/logs/attempt-4-lez_core-patched-close.log.gz`](build/logs/attempt-4-lez_core-patched-close.log.gz)).
`lez_core` with both patches and the module at `21f9edbd` are the packages of
[`e2e/runs/endpoints-lezcore-5/`](../../../e2e/runs/endpoints-lezcore-5/README.md) and
[`e2e/runs/seqnet-logoseth-6/`](../../../e2e/runs/seqnet-logoseth-6/README.md) (`endpoints-lezcore-3` had the module at
`e3e1c38e`; `seqnet-lezkill-1` the packages of attempts 2 and 3: `lez_core` with our first patch, the module at
`d35c9c64`).

## What this shows, and what it does not

- Shows: `lez_core` at its existing pins builds with Nix, as merged and with our patch, once RISC Zero's recursion
  circuit zip is taken from RISC Zero's repository instead of its dead S3 URL; its unit tests pass (60, 64); the module
  and logosctl build and answer their calls in Logos Core (`check.sh`, [`build/check-summary.md`](build/check-summary.md)).
- Does not show: anything about `lez_core` at run time (the U.9 and R.7 records do that with these packages); that the
  packages are byte-identical to 14 November's (they are not); that the 27 November failure had this cause (its log
  was not kept).
- Anyone building LEZ v0.4.0-rc1 (or `lez_core` `cc73ebf`) with Nix hits the same 403: the fix belongs upstream too
  (LEZ's flake fetches the zip by a URL RISC Zero no longer serves; v0.4.0's #1159 removed that fetch along with the
  4.0.x recursion crate).
