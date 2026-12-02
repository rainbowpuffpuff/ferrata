# Helios as a differential oracle for the light-client core

a16z's Helios is an independent Rust light client. Its consensus core (`helios-consensus-core`, the
`ethereum/consensus-core` crate of [a16z/helios](https://github.com/a16z/helios) at tag `0.12.0`, rev
`2af9b41887e069144ee56cd710f3ddca195473f8`, the newest release tag on 18 November 2026) is a dev-dependency of this
test crate only: no guest, program, module or the core itself links it. Two test files run it next to `ferrata-core`
on the same bytes. Both are built and run by `cargo test --workspace` (CI included); the new file's four tests take 8 to 15 s on the
build box.

| Test file | Inputs | Compared after every update | Result (18 Nov 2026) |
|---|---|---|---|
| [`tests/helios_lab_record.rs`](tests/helios_lab_record.rs) (new) | every light-client update the lab recorded and applied on chain: [`lez/lab/results/record/net/`](../../lez/lab/results/record/), Sepolia **125** (39 period updates, 86 finality updates) and mainnet **95** (9 and 86), each from its kept bootstrap and checkpoint | the verdict of ferrata's policy store (`Adoption::OnChain`, what the program runs), its spec store and Helios; the finalized header (slot, beacon root, so the period), the execution block (hash; number where the layout carries the payload header) and execution root; the current and next committees; the optimistic header; whether the update rotated, advanced, adopted (read off each store, equal to the lab's `jobs.tsv` row) | **220 of 220 updates: the same on every update**; the end states equal the lab's `instances.tsv` |
| [`tests/helios_oracle.rs`](tests/helios_oracle.rs) (earlier) | the official consensus-specs `light_client/sync` vectors (v1.7.0-beta.4, minimal preset), step by step; real mainnet and Sepolia fixtures; mutated real data; fabricated participation from 0 to 32 of 32 | verdicts, finalized and optimistic headers (slot, beacon root, execution root) | **33 of the 52 cases** compared (129 steps: 111 updates accepted by both, 15 forced updates, 3 upgrades; by fork Capella 10, Deneb 8, Electra 5, Fulu 6, Gloas 4): all agree. The other **19** (Altair and Bellatrix bootstraps) Helios cannot decode (`NoMatchingVariant`: it decodes light-client data as an SSZ union of layouts in which the header is a variable-size field, so the fixed-size Altair header, used through Bellatrix, does not decode) |

The record replay, per chain (the run's own output, [`results/helios-differential-2026-11-18.txt`](results/helios-differential-2026-11-18.txt)):

| Chain | Updates | Layout upgrades | Rotations | Advances | Adoptions | Finalized periods | End state (equal to `instances.tsv`) |
|---|---|---|---|---|---|---|---|
| Sepolia | 125 (39 period, 86 finality) | 1 (Electra to Gloas) | 38 | 125 | 39 | 1378 to 1416 | slot 11,600,992, period 1416, root `a062b3c8…47fc`; execution block hash `d4179ad8…0283` (the Gloas layout has no block number) |
| mainnet | 95 (9 period, 86 finality) | 0 | 6 | 94 | 7 | 1907 to 1913 | slot 15,676,800, period 1913, root `4429b5f5…d9e7`; execution block 26,437,017, hash `f450ce6b…e49f` |

## The two inputs on which they part

Both are departures of Helios from the light-client specification; ferrata follows the specification. Neither
occurs in the 220 recorded updates nor in the official vectors (the comparisons above would have failed). Both are
reported upstream (a16z/helios issues 871 and 872). Each has a test that builds exactly the triggering data and pins
what each implementation does.

| | Triggering data | The specification | ferrata-core | Helios 0.12.0 | Test |
|---|---|---|---|---|---|
| **#871** identity key | a sync committee in which one member's key is the identity point (`0xc0` and 47 zero bytes, the compressed point at infinity), that member's participation bit set; the signature is the aggregate of the other participants' signatures | `eth_fast_aggregate_verify` → `FastAggregateVerify` runs `KeyValidate` on every participant's key, and `KeyValidate` refuses the identity: invalid | spec store: `Err(PubkeyInvalid)`; policy store: refuses the committee at bootstrap (`CommitteeInvalid`, under both committee checks) | accepts: it adds the participants' keys (with more than half signing, it takes the committee's `aggregate_pubkey` and subtracts the non-participants'), and the identity adds nothing. With 32 of 32 bits set it finalizes the update's header (slot 64 → 72); with 16 of 32 it moves its optimistic header to the attested slot 80 | `helios_871_the_identity_key_among_the_participants` (a fabricated minimal-preset chain whose 32 keys the test holds: no genuine committee holds the identity, whose deposit could not be signed; it does not involve LEZ) |
| **#872** empty finalized header | a genuine finality update (mainnet's kept `00002.finality.electra.ssz`) with its finalized header replaced by the empty `LightClientHeader()`, its genuine (non-zero) finality branch kept; the signature covers only the attested header, so anyone holding a genuine update can build it | a non-zero branch makes it a finality update; at finalized slot `GENESIS_SLOT` the header must be empty and the branch must prove the zero root at the finalized-root gindex; the kept branch proves the real root: invalid | both stores: `Err(FinalityBranchInvalid)`; nothing changes | accepts: `default_header_to_none` turns any finalized header at slot 0 into "no finalized header", and then no finality branch is checked. Its finalized header stays, its optimistic header moves to the attested header (slot 15,625,920 → 15,626,048) | `helios_872_a_finality_branch_under_an_empty_finalized_header`, which also shows the precise trigger (the genuine finalized header with only its slot set to 0: ferrata `FinalizedHeaderInvalid`, Helios accepts) and the control (branch zeroed too: no longer a finality update; the spec store and Helios accept, the policy store, which applies finality updates only, refuses with `NotFinalized`) |

`helios_oracle.rs`'s `where_helios_departs_from_the_specification` pins the same two inputs on fabricated data, with
the departures Helios 0.9.4 had and 0.12.0 no longer has.

## Seeded random mutations of real updates

`helios_oracle.rs`'s `random_mutations_of_real_updates_agree_with_helios` (added 21 November 2026): 2,000 seeded
mutations (seed `0x261121f8`, 400 for each) of mainnet periods 1899–1903's five real updates, each submitted to
ferrata's policy store (what the program runs), its spec store and Helios 0.12.0 as they stand just before that update.
Each mutation flips one to three distinct bits (never the same bit twice, so no flip cancels another) in one region of
the update's SSZ encoding, chosen uniformly, at a uniform offset in it. The spec store and Helios must give the same
verdict and, where both accept, the same finalized and optimistic headers; the policy store may accept only what the
spec store accepts.

| Region | Mutations | Refused by all three | Accepted by the spec store and Helios (same heads) | Of those, refused by the policy store |
|---|---:|---:|---:|---:|
| offset of the attested header | 146 | 146 | 0 | 0 |
| next committee | 131 | 131 | 0 | 0 |
| next-committee branch | 148 | 148 | 0 | 0 |
| offset of the finalized header | 146 | 146 | 0 | 0 |
| finality branch | 149 | 149 | 0 | 0 |
| participation bits | 156 | 156 | 0 | 0 |
| signature | 124 | 124 | 0 | 0 |
| signature slot | 149 | 136 | 13 | 0 |
| attested beacon header | 127 | 127 | 0 | 0 |
| attested execution branch and offset | 158 | 158 | 0 | 0 |
| attested payload | 138 | 138 | 0 | 0 |
| finalized beacon header | 131 | 131 | 0 | 0 |
| finalized execution branch and offset | 154 | 154 | 0 | 0 |
| finalized payload | 143 | 143 | 0 | 0 |
| **total** | **2,000** | **1,987** | **13** | **0** |

Disagreements: 0. The 13 accepted mutations all flip bits of the signature slot's two low bytes: the signature does
not cover the signature slot, and each mutated slot is still after the attested slot and in the same period and fork
(the test's current slot is the signature slot plus one), so the specification accepts the update, and all three
stores do, with the same heads. The
run's output, every accepted mutation listed: [`results/helios-random-mutations-2026-11-21.txt`](results/helios-random-mutations-2026-11-21.txt)
(build box, 21 November 2026, rustc 1.93.0; `cargo test --locked -p ferrata-spectests --test helios_oracle
random_mutations -- --nocapture`).

What this differential cannot give: Helios and ferrata-core are two transcriptions of one specification, and a
mistake both make the same way (or one the specification itself makes) agrees with itself; the mutations are random,
so a structured input that needs several coordinated changes (a re-signed update, a consistent fabricated branch) is
reached only by the targeted tests (`adversarial.rs`, `steps.rs`, `where_helios_departs_from_the_specification`) and
not by this one. Its inputs are narrower than "the light client" in five more ways:

- It judges ferrata-core's native stores (the policy store and the spec store), not the program's step path: `Open`,
  `Miller`, the adoption parts and `Finish`, the signer witness and the compact encodings the program reads are not
  run on these inputs (the LEZ harness's tests and red-team suites run them, on other inputs).
- All five originals are period updates of one stretch of mainnet in the Electra layout: no Gloas update, no fork
  upgrade of the store, no `LightClientFinalityUpdate` form.
- Only the update's bytes are mutated; the bootstrap and the store before each update never are.
- The current slot is the *mutated* update's signature slot plus one (`helios_oracle.rs` `Pair::submit`, `diff.mjs`
  `judge`), so the check that refuses a signature slot in the future is never reached, and the 13 accepted mutations
  follow from that choice: each of them raises the signature slot (by 7 to 5,120 slots; derived from the fixtures'
  bytes and the listed flips), so with the original signature slot plus one as the current slot all 13 would be
  refused.
- Refusal reasons are not compared, only verdicts and heads.

So could a class of forgery be missed? Yes: every forgery that needs a valid signature over changed signed data, or
several coordinated changes, is out of reach of random bit flips by construction. What the run shows is narrower: of
the fields the signature does not cover, only the signature slot let a flip through (the 13 accepted, explained above);
every flip of every other region, covered by the signature or not (offsets, branches, the next committee, participation
bits, both headers and payloads, the signature), was refused by all three stores; and two independent clients decide
as ferrata-core does on 2,005 inputs. A review of the code against the specification by someone who did not
write either is what an audit adds.

## A second client: Lodestar

The same 2,000 mutations, and the five updates as served, judged by Lodestar's light client
(`@lodestar/light-client` 1.43.0, TypeScript, ChainSafe; its `LightclientSpec.onUpdate`; BLS through
`@chainsafe/bls` 8.2.0, which with this lockfile runs herumi's `bls-eth-wasm` 1.7.0, in WebAssembly: its optional peer
`@chainsafe/blst` 1.x, through which it would run blst natively, is one `npm ci` does not install, and the
`@chainsafe/blst` 2.2.0 the light client lists as a dependency is installed but imported by none of its files; so no
code of `blst`, ferrata-core's BLS library, takes part. Measured on the build box, 22 November 2026, after `npm ci` from
the committed lockfile: `@chainsafe/bls` reports its implementation as `herumi`, `node_modules/@chainsafe/blst` is
absent, and the light client's `lib` imports `@chainsafe/bls` and `@chainsafe/bls/types` only;
[`results/lodestar-bls-2026-11-22.txt`](results/lodestar-bls-2026-11-22.txt)): `helios_oracle.rs`'s `export_random_mutations_for_a_second_client` (ignored by default) writes
the corpus with ferrata's and Helios's verdicts and ferrata's heads, and [`lodestar/diff.mjs`](lodestar/diff.mjs) runs
every record through Lodestar against a copy of a store bootstrapped from the same bytes and advanced by the updates
before it (current slot: the signature slot plus one, as on the Rust side). Lodestar must refuse what ferrata's spec
store refuses and accept what it accepts, with the same finalized and optimistic headers.

| | Records | Refused by all four (ferrata's policy and spec stores, Helios, Lodestar) | Accepted by ferrata's spec store and Lodestar (same heads) | Disagreements |
|---|---:|---:|---:|---:|
| the updates as served | 5 | 0 | 5 | 0 |
| mutations | 2,000 | 1,987 | 13 | 0 |

The 13 accepted mutations are the same 13 signature-slot mutations the other three accept. Lodestar keeps a store of
its own design (committees by period, the next one taken from the best valid update when a later period first needs
it; no relevance assertion), not the specification's; on these inputs it decides as the specification's store does.
Its refusals, by message: an invalid finalized or attested light-client header (360, 343), bytes that do not decode
(307), an invalid next-committee or finality branch (279, 243), an invalid aggregate signature (176), a signature
that does not deserialize (124), no committee for the signature's period (133), slots out of order (14, 8). As a check
of the store copy, 40 of the mutations were also run on a store rebuilt from the bootstrap: the same outcome each
time. Output: [`results/lodestar-random-mutations-2026-11-21.txt`](results/lodestar-random-mutations-2026-11-21.txt)
(build box, 21 November 2026, node 22.11.0; 290 s).

Pins (`lodestar/package.json`): Lodestar 1.43.0 is the last published `@lodestar/light-client`; its own packages are
pinned to 1.43.0, and the `@chainsafe` SSZ packages to the versions published before it (`ssz` 1.6.0,
`persistent-merkle-tree` 1.3.0, `as-sha256` 1.2.4: the newer `ssz` refuses a list limit `@lodestar/types` 1.43.0
declares). `@lodestar/config` 1.43.0 lists `@lodestar/spec-test-util` (a test helper) as a dependency, and every
`spec-test-util` since 1.39.0 depends on `vitest` through a pnpm `catalog:` specifier npm cannot install, so an empty
stand-in replaces it: `lodestar/stub-spec-test-util`, a dependency of the manifest itself, which the override
(`$@lodestar/spec-test-util`) gives `@lodestar/config` too; `npm ci` links `node_modules/@lodestar/spec-test-util` to
it, and nothing imports it at run time. The lockfile also holds `tar` 6.2.1 and `glob` 10.5.0, which npm marks
deprecated: they belong to `node-gyp`, a dependency of `@chainsafe/blst` 1.x, the optional peer `npm ci` does not
install, so all three stay in the lockfile only (absent from `node_modules` after `npm ci`, measured the same day). Run again from this lockfile (build box, 21 November 2026, `npm ci`): the same output but
for the elapsed time (326.2 s).

```sh
cargo build --locked -p ferrata-spectests --tests
FERRATA_DIFF_CORPUS=<dir> cargo test --locked -p ferrata-spectests --test helios_oracle export_random -- --ignored
cd crates/ferrata-spectests/lodestar && npm ci && node diff.mjs <dir>     # exits 1 on any disagreement
```

## Program step-path differential oracle (24 November 2026)

[`tests/helios_step_oracle.rs`](tests/helios_step_oracle.rs) closes the gaps listed above by running
`helios-consensus-core` 0.12.0, **source unmodified** (`a16z/helios` rev
`2af9b41887e069144ee56cd710f3ddca195473f8`, source SHA-256
`17be8945b6af08d5b07da5f84d734c09c9375d86f982713beaf1a9cdfa410a20` over its 11 files, no `[patch]` overrides in root
manifests or `.cargo/config.toml`), **built with this repo's lockfile** (differing from Helios's own workspace lockfile
in `ethereum_ssz` 0.9.1 vs 0.9.0, `typenum` 1.20.1 vs 1.18.0, `alloy-primitives` 1.7.3 vs 1.6.0, and `ethereum_hashing`
from crates.io rather than Helios's workspace `[patch]`), directly against **Ferrata's program step path** — a native
mirror of the handler sequence in [`lez/guests/program/src/main.rs`](../../lez/guests/program/src/main.rs) calling
`CompactBootstrap`, `CompactUpdate::layout_of`/`decode`, `steps::store_for_update` (in-place fork upgrade),
`SignerWitness`, `steps::step1` (`Open`), `Job::step2` (`Miller`), multi-part `Job::adopt`, `Job::step3` (`Finish`),
`steps::apply`, `CompactStore`, and `HeaderRecord` (both the public multi-transaction job path and the single-transaction
`VerifyAll` path), alongside `FinalizedStore(Adoption::OnChain)` and `LightClientStore`. Any unexpected disagreement
fails with the full serialized input and state diff written out (and dumped to `$FERRATA_ORACLE_FAILURES_DIR` when set).

### BLS libraries compared (not `blst` on both sides)

| Implementation | BLS library | Version & lockfile checksum / pin |
|---|---|---|
| Ferrata program step path (`ferrata-core`, native tests) | `blst` (C/asm, NCC Group audited upstream) | `blst 0.3.17`, checksum `c20659f9bbee16cbbd2f7393e40ab6309f5a98f76a2eb57a995ec508b72387fe` |
| Ferrata attestation guest (`lez/guests/program`, `rv32im`) | RISC Zero accelerated `blst` fork | `blst = "=0.3.16"` patched from `risc0/blst` tag `v0.3.16-risczero.0` (not exercised natively) |
| `helios-consensus-core` 0.12.0 (source unmodified, built with this repo's lockfile) | Pure-Rust `bls12_381` (zkcrypto, `sha2 0.9.9`, manual `point * r` G2 subgroup check) | `bls12_381 0.8.0`, checksum `d7bc6d6292be3a19e6379786dac800f551e5865a5bb51ebbe3064ab80433f403` (does **not** link `blst`) |
| Lodestar `@lodestar/light-client` 1.43.0 | Herumi `bls-eth-wasm` 1.7.0 via `@chainsafe/bls` 8.2.0 | WebAssembly (does **not** link `blst`) |

`helios_pin_is_unmodified_0_12_0` asserts these exact pins, checksums, source-tree SHA-256, and the absence of
`[patch]` overrides in root manifests and `.cargo/config.toml` on every CI run. Because Helios 0.12.0 uses pure-Rust
`bls12_381` rather than `blst`, the differential oracle cross-checks independent BLS implementations as well as
independent SSZ, Merkle, and light-client logic.

### What is compared and case counts (24–25 November 2026)

| Suite / test (`tests/helios_step_oracle.rs`) | Scope | Cases | Result | Runs in CI? |
|---|---|---:|---|---|
| `helios_pin_is_unmodified_0_12_0` | `Cargo.lock` pin, `bls12_381` / `blst` checksums, no `[patch]` (manifests + `.cargo/config.toml`), `helios-consensus-core` source SHA-256 (11 files) | 1 check | pass | yes (`test`) |
| `every_recorded_real_update_in_repo_agrees_with_helios_on_step_path` | **Every** recorded real update in the 26 directories of the repo that hold `.ssz` files (15 bootstraps, 329 updates: 128 mainnet across periods 1899–1903, 1918–1922 & 1906–1914; 201 Sepolia across periods 1378–1417, 1422 & 1425; 110 period + 219 finality; 279 unique payloads by SHA-256; Electra, Gloas, and the Electra→Gloas fork upgrade), plus a repo-wide completeness check asserting 342/342 non-vector `.ssz` files are covered (the run of 28 November; the LEZ v0.4.1 attestation record's four of 1 December came later, replayed by the test's block 15, not in this run) | 344 (15 bootstraps + 329 updates) | 328 applied by step path, 1 valid optimistic-only `NotNewer`; **0 disagreements** | yes (`test`) |
| `official_sync_vectors_agree_with_helios_on_step_path` | All 33 Helios-decodable `consensus-specs` v1.7.0-beta.4 `light_client/sync` vectors (Capella through Gloas) through Helios and the step path | 111 updates across 33 cases (9 in-place fork upgrades): **96** compared verdict & state against Helios; **15** after a Helios `force_update` (in 5 cases) checked one way | 96 two-way compared (61 applied, 35 policy-refused); 15 post-`force_update` checked one way (0 applied, 15 refused); **0 disagreements** | yes (`test`) |
| `every_field_mutation_agrees_with_helios_on_step_path` | Structured single-field, branch-node, committee, signature (G2 non-subgroup, identity, wrong-message), bitvector, slot/clock/period/fork-edge, and SSZ-framing mutations (host-side decoders: `ferrata-core` `LightClientUpdate::decode` for period updates, test-local decoder for finality updates) across all 4 real update shapes (Electra period, Electra finality, Gloas period with Electra→Gloas upgrade, Gloas finality); plus **17** bootstrap (14) and store (3) mutations judged against Helios; plus **18** step-path-only `CompactUpdate` (4), `SignerWitness` (6), and `Job` step-order/digest (8) refusals (no Helios side) | 502 (467 update mutations + 17 bootstrap/store differential + 18 step-path-only wire/witness/job refusals) | Update mutations: 16 accepted by both, 439 refused by both, 4 valid optimistic-only in Helios/spec (policy-refused by step path; 443 non-#872 step-path refusals), 8 #872 pins; all 17 bootstrap/store refused by both; all 18 step-path-only refused; **0 disagreements** | yes (`test`) |
| `adopted_keys_must_match_committee_key_root_on_step_path` (and `tests/steps.rs::adopted_keys_must_match_committee_key_root`) | Step-path-only adoption key-root binding guard (no Helios side): adopting a bootstrap or `next_sync_committee` with two distinct keys swapped (within-part and cross-part; G1 aggregate sum preserved, `pubkeys_root` changed) on both 2-part public jobs and 1-part `VerifyAll` | 8 step-path-only refusals | All 8 refused with `CommitteeInvalid` (fails on mutant dropping the `pubkeys_root` Merkle check in `AdoptionProgress::add_part`) | yes (`test`) |
| `resigned_semantic_edges_agree_with_helios_on_step_path` | Fabricated re-signed updates (32-key Electra, Electra→Gloas fork-version `signature_slot - 1` boundary, 3 malformed committee adoptions under `StricterOnChainAdoption`, #871/#872/#751 pins, and 512-key mainnet 341 vs 342 threshold) | 45 | **0 unexpected disagreements** | yes (`test`) |
| `ci_fast_random_mutations_agree_with_helios_on_step_path` | Fast CI seeded random mutations (seed `0x26112401`, 100 each across 4 base updates: Electra finality, Electra period, Gloas finality, Gloas period+fork upgrade; half at fixed `current_slot`, half at `mutated_sig_slot + 1`) | 400 | 397 refused, 0 accepted at fixed clock, 3 accepted at dynamic clock; **0 disagreements** | yes (`test`) |
| `full_random_mutations_across_all_layouts_agree_with_helios_on_step_path` (`#[ignore]`) | Full seeded random sweep over the same 4 base updates as the CI subset with a distinct seed (`0x261124ff`, 2,500 per class, fixed and dynamic clocks) | 10,000 | 9,975 refused, 1 accepted at fixed clock (lowered `signature_slot` still `> attested_slot` in same period/fork), 24 accepted at dynamic clock; **0 disagreements** | full script (`scripts/helios-oracle-full.sh`) |
| **Step-path oracle totals** | CI fast subset (7 default tests, **16–20 s**): **1,410 cases** (1,384 Helios-judged + 26 step-path-only refusals) + 1 pin check; full step-path suite: **11,410 cases** + 1 pin check (plus `helios_lab_record`'s 246 lab updates and `helios_oracle`'s 2,000 mainnet mutations) | **11,410** step-path cases | **0 unexpected disagreements** | CI + full script |

On every accepted differential case, the oracle asserts bit-for-bit agreement between Helios 0.12.0, Ferrata's public
step job, Ferrata's `VerifyAll` path, and `FinalizedStore(Adoption::OnChain)` on `ApplyOutcome` (`rotated`, `advanced`,
`adopted`), `CompactStore` finalized/current/next roots, and `HeaderRecord` (slot, beacon root, execution root,
block hash, and block number where the layout carries a payload header).

### What this oracle does not cover

- **Shared specification or transcription blind spots**: Helios and Ferrata implement the same Ethereum Altair–Gloas
  light-client specification; a bug in the specification itself, or a shared misreading both clients make, will agree.
- **RISC Zero `rv32im` guest execution and accelerated `blst`**: the native step-path oracle runs `ferrata-core` on
  `x86_64` with upstream `blst 0.3.17`, not the `lez/guests/program` ELF compiled for `riscv32im-unknown-none-elf`
  with RISC Zero's `v0.3.16-risczero.0` accelerated `blst` patch.
- **The LEZ actor shell and guest wrapper**: `ProgramStepState` is a native mirror of `lez/guests/program/src/main.rs`'s
  call sequence rather than the guest binary itself (if `main.rs` changes, the mirror does not follow automatically).
  PDA key derivation, LEZ account authorization, `timestamp_window` clock enforcement (`main.rs` passes
  `update.signature_slot` to `steps::step1` and leaves `current_slot >= signature_slot` to LEZ's validity window), and
  record write-once storage are tested by the `lez-harness` suites rather than this oracle.
- **No Helios comparison on step-path-only checks and post-`force_update` vector steps**: the 18 wire/witness/job
  refusals (`CompactUpdate`, `SignerWitness`, `Job`) and 8 adoption key-root binding refusals
  (`adopted_keys_must_match_committee_key_root_on_step_path`) assert Ferrata step-path invariants directly without a
  Helios side; the 15 official sync-vector updates that follow a Helios `force_update` (in 5 of 33 cases) are checked
  one way (the step path never finalizes a header Helios never finalized; all 15 refused). Host-side finality-update
  SSZ-framing mutations exercise a test-local decoder rather than `lez/advance::decode_finality_update`.
- **Pre-Capella vectors**: the 19 Altair and Bellatrix `consensus-specs` sync cases Helios 0.12.0 cannot decode
  (`NoMatchingVariant`) are tested by `ferrata-spectests`'s own `vectors.rs` and `steps.rs`, not against Helios.
- **Refusal reason codes**: verdicts and post-states are compared, not error-variant strings (error codes and
  atomicity are pinned by `adversarial.rs`, `mutation_guards.rs`, and `lez/harness/tests/exit_codes.rs`).
- **Independent security audit**: differential testing against Helios and Lodestar raises confidence in specification
  conformance, but does not substitute for an external third-party audit of `ferrata-core` and the guest program.

See [`docs/rows/helios-oracle.md`](../../docs/rows/helios-oracle.md) for the proposed RFP-021 R.6 / RFP-022 R.6
row updates.

## Re-run

Fast CI subset (runs automatically inside CI's `test` job, 16–20 s):

```sh
scripts/fetch-vectors.sh
cargo test --locked -p ferrata-spectests --test helios_step_oracle -- --nocapture
```

Full step-path + legacy Helios differential run (recorded 28 November 2026 on `x86_64` Linux, rustc 1.93.0, 130 s on a
laptop, 11,410 step-path cases + 246 lab-record updates + 2,000 mainnet mutations, 0 unexpected disagreements,
[`results/helios-step-oracle-2026-11-28.txt`](results/helios-step-oracle-2026-11-28.txt), path-redacted; with the 8
adoption key-root binding cases and the Sepolia data of the LEZ v0.4.0 port's sequencer-attest run of 28 November
2026, a bootstrap and three updates in `e2e/runs/ci-sequencer-attest-v040/fresh/` (the run the zone piece recorded
there at 10:51Z; an earlier recording of this run, with the rehearsal's two older finality updates, gave the same counts). The run before it, of 24 November 2026
([`results/helios-step-oracle-2026-11-24.txt`](results/helios-step-oracle-2026-11-24.txt), 223 s on a laptop / 168 s
reproduced on the build box), ran 11,392 step-path cases, before both):

```sh
bash scripts/helios-oracle-full.sh --out crates/ferrata-spectests/results/helios-step-oracle-2026-11-28.txt
```

Earlier build-box run (18 November 2026, rustc 1.93.0, 4 + 9 tests passed):
[`results/helios-differential-2026-11-18.txt`](results/helios-differential-2026-11-18.txt). The record tests read
the lab's record as committed; when the lab's record grows, they replay the new updates too, and
`every_recorded_real_update_in_repo_agrees_with_helios_on_step_path` walks the working tree and fails with actionable
instructions if any new `.ssz` file is added without being replayed (or explicitly excluded with a reason in
`NON_REPLAY_SSZ`).
