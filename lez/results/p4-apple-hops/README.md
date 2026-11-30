# Apple Silicon and laptop hop measurements (RFP-021 P.4)

This directory is for **collected** records of the two private-claim cases below. No measured record is committed yet.

- `prove_vault_claim --hops 1` (the binary’s default shape, **bare**);
- `prove_vault_claim --hops 2 --shape wallet`.

The two commands include `--tx-out` in their run records to retain each proven transaction. They make real proofs and
settle them with receipt verification in the same invocation. Record wall-clock time and both BSD `time -l` peak RSS
and sampled r0vm RSS are retained; this is not a dev-mode run.

## GitHub Apple Silicon runner

Dispatch `.github/workflows/macos.yml`’s **`p4-hops-apple`** job. It builds the native binary and runs the two cases on
`macos-15`, then uploads `p4-apple-hops-macos-15`. The actual chip, model, RAM and OS come from `sysctl`/`sw_vers` in
the record; `macos-15` is not by itself an assertion that the result came from an M1.

To make a downloaded artifact available to the repository verifier, put its contents in
`lez/results/p4-apple-hops/github-macos-15/`, then run:

```sh
python3 -I scripts/verify.py p4-apple-hops
```

## A real laptop

On a native arm64 MacBook, from the repository root, with LEZ’s pinned upstream sources fetched and RISC Zero 3.0.5
installed under `RISC0_HOME`:

```sh
RISC0_HOME="$HOME/risc0-home-lez" python3 -I bench/perf/p4_apple_hops.py \
  lez/results/p4-apple-hops/laptop --machine-kind laptop
python3 -I scripts/verify.py p4-apple-hops
```

The command rejects an existing output directory and a machine not identifying itself as a MacBook. Run on mains power
with other work closed. A GitHub-hosted record and a laptop record remain separate directories and separate machine
facts; neither is extrapolated from the other. The verifier checks independently re-derived figures and calls no proof
a measurement until the corresponding raw logs are present.
