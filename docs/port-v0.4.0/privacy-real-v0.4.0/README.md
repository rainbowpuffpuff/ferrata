# The privacy suite with real proofs on LEZ v0.4.0 (20 users; a 20-core desktop, CPU proving)

The privacy suite of [`docs/privacy/RESULTS.md`](../../privacy/RESULTS.md) runs in CI on LEZ v0.4.0 in dev mode (fake
receipts) with a mock verifier on the Ethereum side: [`docs/privacy/generated-v0.4.0/`](../../privacy/generated-v0.4.0/summary.md),
EVIDENCE row 311. This record is the same suite with **real proofs**, made as the release candidates' real-proof record
([`docs/privacy/real/`](../../privacy/real/RESULTS.md), `scripts/privacy/real.sh`) was made, with a CPU in place of the
GPU: every private claim and burn proven and its receipt verified by LEZ's settlement before the state changed, every
release statement proven, wrapped to Groth16 and checked in the vault by RISC Zero's Groth16 verifier 3.1.0. It sits
here, beside the dev-mode tables rather than under `docs/privacy/`, because it landed after the port's CI gating runs,
when `docs/privacy/` (read by CI's privacy job) could no longer change without costing the gates.

**Result.** 20 of 20 users each way ran with real proofs: **40 of 40** private LEZ transactions (20 claims, 20 burns)
proven and settled with their receipts verified, and **20 of 20** releases proven, wrapped to Groth16 and accepted by
the vault's real verifier (none in dev mode, none on the mock). `scripts/privacy/check-results.py`: checks 0-4: 29 of 29
(its check 5, the comparison with a published copy, has no published real-proof copy to compare with here). The gate
passes for every private step: private claims (226,358 bytes each), private burns (225,841) and releases (580 bytes of
calldata) are byte for byte identical once nullifiers, fresh randomness, a user's own address, time and fields shown to
be functions of the record's own public data are cut; the plaintext variant still fails it, as designed. The adversary
stays at chance (5.0%, 0 of 20 identified) on deposit → claim and burn → release, and at 100% on the linkable variants;
0 of 680 hidden values are found in the public bytes; recovery from the seed alone finds 10 of 10 unclaimed deposits and
10 of 10 unreleased burns, and takes 0 of the other users' items. **No field links a deposit to its claim or a burn to
its release.** What real proofs add is classified and tested: the receipt's STARK proof and the Groth16 proof are fresh
randomness, the claim digest the seal carries is a function of the transaction's public message (v0.4.0 prunes the
claim to that digest: `ReceiptClaim::ok` of the exact journal, checked from the public bytes for 40 of 40), everything
else in a proof is constant (below).

## What ran, and where

| | |
|---|---|
| machine | a 20-core desktop (Intel Core Ultra 7 265KF, CPU proving): 16 threads (`RAYON_NUM_THREADS=16`, `nice 10`), the other cores left to the machine's owner; no GPU. The machine was shared: the bridge's RISC Zero home was downloaded and unpacked during claims 01–03 (17:55–17:59Z; they took 143.8, 143.9 and 144.2 s, the slowest claims); the machine's other programs shared it throughout |
| code | commit `875951ee` (branch `lez-040r-privacy`: the privacy suite of `908723d1` merged with the integrated `lez-040r-verify` at `cb64a5d0`, which holds the v0.4.0 builders), cloned from a git bundle; LEZ v0.4.0's sources by `scripts/fetch-upstream.sh`, selected with `lez/scripts/lez-select.sh v0.4.0` |
| toolchains | Rust 1.98.1 and 1.93.0 by rustup (the repository's pins); RISC Zero 3.1.0 by `rzup`: cargo-risczero and r0vm 3.1.0 (r0vm sha256 `990c7e55…9310`), guest toolchains rust 1.91.1 (LEZ's guests) and 1.88.0 (the bridge's), cpp 2024.1.5; Foundry 1.3.6 by `foundryup`, solc 0.8.26; all user-level |
| programs | the bridge program's v0.4.0 build `7e39359d…26e0` (the LEZ half stops before its first proof unless its id is this, `FERRATA_EXPECT_BRIDGE_IMAGE_ID`); LEZ v0.4.0's privacy-preserving circuit as built in this tree, `1fb2b4f9…5577`; the release program [`release_31`](../../image-ids.md) `0xf279af41…a6fd` (its binary as docs/image-ids.md records it, sha256 `d0fdcac9…e2ac`, its id recomputed on the desktop before the first proof; see "Findings" for the desktop's own build); the vault (`vault/src` of this commit) with RISC Zero's `RiscZeroGroth16Verifier` (risc0-ethereum v3.1.0 `ControlID`) |
| LEZ half | `lez/harness/tests/privacy_suite.rs` (`privacy_suite_lez_half`, built on the desktop) with `FERRATA_PRIVACY_PROOFS=real` and `RISC0_DEV_MODE` unset; r0vm 3.1.0 as the prover; each private transaction settled by the harness with its receipt verified (`Proof::is_valid_for`) |
| releases | each release statement's succinct proof and `identity_p254` step on the desktop (`ferrata-e2e prove`, `ferrata-e2e p254`); the Groth16 step in RISC Zero 3.1's prover image (`risczero/risc0-groth16-prover:v2026-10-20.1`, CPU) on the build box through `e2e/crown/wrap.py` (the image needs Docker, which the desktop did not get); each Groth16 receipt assembled and verified on the desktop together with its succinct receipt (`ferrata-e2e groth16`, `ferrata-e2e verify`) |
| Ethereum half | Foundry on the desktop: `vault/script/privacy-half.sh` (`vault/test/PrivacySuite.t.sol`) with `release-seals.json`: the 20 releases verified by `RiscZeroGroth16Verifier` 3.1.0, the first one also sent with one seal byte flipped and refused; the checkpoint (the burn root's acceptance) on the mock, as in every pass |
| when | 28 November 2026 (the desktop's clock): LEZ half 17:50:56–19:16:41Z (5,145 s); vault half on the mock and the first analysis 19:16:41–19:17:04Z; releases 19:21:43–19:31:53Z (610 s); Groth16 steps on the build box 19:22–19:32Z; Groth16 receipts, the vault half with the real verifier, the analysis and `proofs.py` 19:32:51–19:33:17Z; the dev-mode run 19:33:17–19:34:01Z; the analysis again with three more control receipts 19:35:45Z |

Real here: 40 of 40 private LEZ transactions (each receipt verified by LEZ's settlement before the state changed) and
20 of 20 releases (succinct and Groth16 receipts both verified by `ferrata-e2e` against `release_31` and the native
journal; each release accepted by the vault's real Groth16 verifier). Not real, as in every earlier pass: the burn
root's acceptance on Ethereum (mock checkpoint seal), the Ethereum records LEZ reads (synthetic, cross-checked equal to
the vault's deposit roots), and the naive variants (models: no delivered program computes `N = fid` or `NOut = burnId`;
the naive releases run on the mock).

## The gate and the adversary ([generated/summary.md](generated/summary.md))

| records | bytes, real proofs (dev mode) | identical once nullifiers, fresh randomness, own addresses, time and functions of public data are cut |
|---|---|---|
| deposit (A: private destinations) | 100 (100) | yes |
| deposit (B: public destinations) | 100 (100) | yes |
| claim, private (default) | 226,358 (3,345) | yes |
| claim, naive nullifier N = fid | 226,358 (3,345) | yes |
| claim, plaintext | 2,077 (2,077) | **no**, as in every pass (the declared accounts, then the witness) |
| burn, private holding | 225,841 (2,828) | yes |
| release, NOut of the release statement | 580 (324) | yes |
| release, naive NOut = burnId | 324 (324) | yes |

| game | success | exactly identified |
|---|---:|---:|
| inbound, private (default) | 5.0% | 0 of 20 |
| outbound, private (default) | 5.0% | 0 of 20 |
| inbound, naive nullifier N = fid / plaintext claim (controls) | 100% / 100% | 20 / 20 of 20 |
| outbound, naive NOut = burnId (control) | 100% | 20 of 20 |
| round trip: deposit to release (informational) | 5.0% | 0 of 20 |
| on LEZ: claim to burn (informational) | 5.0% | 1 of 20 |

The claim-to-burn game is informational, as on the release candidates. With real proofs its adversary always has one
best candidate (the seals' shared runs break the ties dev mode leaves: "1: 20" candidate sets, against "1: 1, 20: 19" in
dev mode), and it is right for 1 of 20 burns, the count a uniform guess gives; the same-user pairs share no more runs
than strangers (below).

## What real proofs add to the public data

Every part of a LEZ v0.4.0 proof and of a release's Groth16 calldata is classified in
[generated/fields.md](generated/fields.md): `proof.seal.stark` (222,540 bytes) is fresh randomness, `proof.seal.claim_digest`
a function of public data (the digest of `ReceiptClaim::ok(circuit, journal)` of the transaction's own message: 20 of 20
claims and 20 of 20 burns), and `proof.control_id`, `proof.control_inclusion_proof`, `proof.hashfn`,
`proof.seal.control_root`, `proof.seal.length` and `proof.verifier_parameters` are constant across the twenty; the
release's seal selector, offset, length and padding are constant, its Groth16 proof (a, b, c) fresh.

Runs that recur across the LEZ seals: 22,136 of 2,075,822 indexed windows recur in 2 to 40 records, and every pair of
records shares some (780 of 780). They are RISC Zero 3.1's, not the users': a user's own claim and burn share 499–870
windows (median 586, 20 pairs), strangers' claims and burns 414–922 (median 589, 380 pairs), and receipts of other
v0.4.0 proofs made on another machine earlier the same day (the build box, 13:15–13:26Z; `lez/results/v0.4.0/p4-minimum/runs/cpu16/`:
a claim, a burn and an attestation, another program; paths and sha256 of all six control receipts in [controls.json](controls.json)) share 460–868, 529–843 and 513–1,006 windows per record (medians 671.5, 651.5,
699.5). The release candidates' receipts (RISC Zero 3.0.5, another recursion circuit) share none. No run of a Groth16
proof recurs in a second release (1,220 windows).

## Proving times and sizes (measured; [proofs.json](proofs.json) has every proof)

| step | proofs | time per proof on this machine | proof | transaction / calldata |
|---|---:|---|---:|---:|
| LEZ private claim (succinct, r0vm 3.1.0, 16 threads) | 20 | claims **140.7–144.2 s**, median 142.2 s (sum 2,847 s) | 223,047 B | 226,358 B |
| LEZ private burn (succinct) | 20 | burns **112.6–114.8 s**, median 113.7 s (sum 2,273 s) | 223,047 B | 225,841 B |
| release: succinct (77,736 user cycles, 1 segment, 131,072 cycles) | 20 | 10.6–10.8 s, median 10.7 s | 223,930 B | |
| release: `identity_p254` | 20 | 19.6–20.0 s, median 19.8 s | | |
| release: Groth16 prover (build box, CPU) | 20 | 11–17 s, median 15 s (74–109 CPU-s) | 260 B seal (receipt 1,201 B) | 580 B |

The vault suite's gas with the real verifier: 287,543,731 for the whole Ethereum half (248,309,998 on the mock).
Build-box spend for the 20 Groth16 steps: about 0.2 USD (estimates; proofs.json's per-step figures add to 0.20).

## Compared with dev mode ([dev/](dev/summary.md): the same test binary on the same desktop, dev mode, mock verifier)

The dev-mode run of the same binary passes check-results.py's 33 of 33 against
[`docs/privacy/generated-v0.4.0/`](../../privacy/generated-v0.4.0/summary.md): its four files equal the published ones
byte for byte apart from the proving times, so this machine and this commit reproduce CI's tables. Against them the
real-proof tables differ only where real proofs must: the claims' and burns' sizes (fake receipts of 34 bytes in dev
mode), the proof rows and fields above, the releases' calldata (580 bytes with a Groth16 seal, 324 with the mock's) and
gas (release statements 308,514 against 83,597; the naive releases, on the mock in both runs, 84,829 against 83,597: the
suite's verifier routes them through one more call when real seals are present), the claim-to-burn game's
tie-breaking, and the shared-run lines.

## Findings

- **The desktop's own build of the release guest is not `release_31`.** `cargo build --release -p methods` in
  `bridge/` with `scripts/guest-rustc` and `RISC0_BUILD_LOCKED=1` (guest Rust 1.88.0, cpp 2024.1.5, RISC Zero 3.1.0, as
  docs/image-ids.md records the build of 23 November) gave `0xfc50fbc34f3ecddcfb5be6abcbfafd4f721aaea96b781c990458b19a530dabe3`
  (binary sha256 `e00eb7ed…68cb`, user ELF sha256 `d45f3ed2…4825`, 230,360 bytes, the same size), not `release_31`
  (`0xf279af41…a6fd`, user ELF `3303ae81…1722`), although nothing the release guest compiles has changed since that
  build (`fce77353..875951ee` touches none of `bridge/guests`, `bridge/crates/ferrata-bridge-core`, `bridge/methods`,
  the lockfiles, `.cargo/` or the wrapper). The paths in the ELF are remapped as the wrapper intends, and LEZ's guests
  built on the same desktop (guest Rust 1.91.1) did reproduce this tree's v0.4.0 bridge program `7e39359d…26e0`; the
  cause was not found in the time (candidates: the build user's home layout, the rzup toolchain's build). The run therefore proved with
  `release_31`'s recorded binary (logs/steps.txt: `rel-stage exit 1`, then `rel-stage31 exit 0`; the desktop build's
  ids and hashes: logs/release-desktop-build.log). Recorded so that the
  guest build's reproducibility on a third machine is checked again.
- The informational claim-to-burn game identifies 1 of 20 exactly (dev mode: 0 of 20); see above.

## Files

- `generated/`: `scripts/privacy/adversary.py`'s output for this run (`results.json`, `summary.md`, `fields.md`, `b6.md`).
- `dev/`: the same for the dev-mode run of the same binary on the same machine.
- `proofs.json`: `scripts/privacy/proofs.py`'s summary: per private LEZ transaction its proving time, receipt and
  transaction sizes, sha256 and what the collector checked from the public bytes; per release its succinct proof,
  `identity_p254` step, the Groth16 prover's run, the seal itself and the verifications; the run's record
  (`gpu_container`: here the desktop's, "gpu" none).
- `release-journals.json`: each release's journal as `ferrata-e2e groth16` wrote it, with the sha256 both
  verifications printed: with `proofs.json`'s seals, what `seals-v3.1` and `lez040-privacy-real` verify offline.
- `controls.json`: the six unrelated receipts the analysis compared the seals with (paths in this tree, sha256).
- `eth-private-releases.jsonl`: the 20 private releases as the Ethereum half sent them (`eth:release:private:00` to
  `19`): each the raw archive's `privacy/eth.jsonl` line, unchanged (the call of the vault's `release` with its request
  and seal, the Release event, the state writes and balances; public data of the suite's local chain).
- `logs/`: the steps' log (one line per step; the setup is resumable and drops the lines of failed attempts: its
  first RISC Zero step stopped on a listing's broken pipe, and its first harness build lacked RISC Zero's C++
  toolchain, which LEZ v0.4.0's guest `blst` needs), the LEZ half's log (one line per proof), the releases' and the
  finish step's lines, the vault halves' and the analyses' output. Paths on the desktop are written `<work>`.

The raw data (the transactions, receipts, scenario and Ethereum records of both runs, 111,820,800 bytes as one tar) is
not committed; its sha256 is `75460a7c8475f2393c8615125a42f83def560a81779012daddf6eb3e308a038f`.

## Check

`python3 -I scripts/verify.py lez040-privacy-real seals-v3.1` (offline, standard library): the tables under
`scripts/privacy/check-results.py`'s checks 0-4, run over the committed `results.json` with that script's own
functions, and what `results.json` and `summary.md` say against `proofs.json` (real proofs, succinct receipts, every
public check 20 of 20, the sizes); the programs (`ferrata_bridge_040` of docs/image-ids.md, the circuit of the published
dev-mode tables); the 40 private LEZ transactions' proofs (succinct, the claim pruned to `ReceiptClaim::ok` of its
exact journal and carried by the seal) against `results.json`'s summary and the LEZ half's log line by line; each
release seal verified in pure Python (`scripts/verifylib/groth16.py`) against `release_31` and its journal, each
journal naming this run's chain, vault and configuration and no two alike; each journal decoded and held to its own
public release in `eth-private-releases.jsonl` (the same index: NOut, burn root, token, recipient, relayer and relay fee
those of the request the transaction sent, amount and the rest those of its Release event, the vault it called the
journal's, the seal it carried `proofs.json`'s; no NOut twice); the releases', finish and vault logs; the
run's record (release id, r0vm 3.1.0, the LEZ half's exit, CPU only on this machine); the control receipts' sha256;
this README's counts, times and gas (the vault half's above the mock run's); `dev/` against `docs/privacy/generated-v0.4.0/`. Tamper tests (34 altered
records, each refused, among them two releases' proofs swapped; 3 baselines; the ABI constants recomputed):
`python3 -I scripts/test_verify_privacy_real040.py`.

## Reproduce

On a Linux machine with the toolchains above (user-level; nothing here needs root), from this commit:

```bash
scripts/fetch-upstream.sh && lez/scripts/lez-select.sh v0.4.0
(cd lez && RISC0_HOME=<home of rust 1.91.1> cargo test -p harness --locked --test privacy_suite --no-run)
# the LEZ half (CPU: about 40 x 2 minutes on 16 threads)
(cd lez/harness && FERRATA_PRIVACY_PROOFS=real FERRATA_PRIVACY_DIR=$PWD/../../target/privacy RISC0_HOME=<same> \
   FERRATA_EXPECT_BRIDGE_IMAGE_ID=7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0 \
   ../target/debug/deps/privacy_suite-<hash> --exact privacy_suite_lez_half --nocapture --test-threads 1)
# ferrata-e2e (bridge/, guest Rust 1.88.0) and release_31's binary (docs/image-ids.md; check its id)
(cd bridge && cargo build --release -p ferrata-e2e --locked); E=bridge/target/release/ferrata-e2e
$E image-id release.bin   # 0xf279af41...a6fd
for k in $(seq -w 0 19); do d=R/release-$k
  $E prove --program release.bin --input target/privacy/releases/release-$k.input --meta target/privacy/releases/release-$k.json --out-dir $d
  $E p254 --receipt $d/receipt-succinct.bin --image-id 0xf279af41...a6fd --out-dir $d/p254
  FERRATA_WRAP_PROFILE=<profile> python3 e2e/crown/wrap.py $d/p254/input.json $d/p254/proof.json   # or the prover image with Docker
  $E groth16 --receipt $d/receipt-succinct.bin --image-id 0xf279af41...a6fd --proof $d/p254/proof.json --out-dir $d/groth16
  $E verify --receipt $d/groth16/receipt-groth16.bin --image-id 0xf279af41...a6fd --meta target/privacy/releases/release-$k.json
done
# release-seals.json ({"release_image_id", "seals": the 20 groth16/seal.hex}) into target/privacy, then
FERRATA_PRIVACY_DIR=target/privacy vault/script/privacy-half.sh
FERRATA_PRIVACY_CONTROL_RECEIPTS=<the six receipts named in "What real proofs add"> \
  python3 -I scripts/privacy/adversary.py target/privacy OUT/generated
python3 -I scripts/privacy/check-results.py OUT/generated --committed OUT/generated
python3 -I scripts/privacy/proofs.py RUN OUT/proofs.json   # RUN: data/ -> target/privacy, releases/ -> R, run.json
```

## Not covered

- The guest build's reproducibility on this machine (Findings); the proofs use `release_31`'s recorded binary.
- The burn root's acceptance on Ethereum stays on the mock checkpoint verifier; the naive variants are models.
- LEZ v0.4.0's admission evidence (in real wallet transactions) is not in the suite's builders, as in the dev-mode run.
- Timing and amounts are uninformative by construction (one denomination, random orders); network metadata is out of
  scope; the claim-to-burn and round-trip games are informational, as on the release candidates.
- The tables are what `adversary.py` made of the raw data (not committed); the check re-reads the committed tables,
  proofs, seals and the 20 private release transactions, not the rest of the raw bytes (the LEZ transactions among them).
