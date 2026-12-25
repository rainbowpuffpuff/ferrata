# Ferrata

[![ci](https://github.com/rainbowpuffpuff/ferrata/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rainbowpuffpuff/ferrata/actions/workflows/ci.yml)
[![public-testnet](https://github.com/rainbowpuffpuff/ferrata/actions/workflows/public-testnet.yml/badge.svg?branch=main)](https://github.com/rainbowpuffpuff/ferrata/actions/workflows/public-testnet.yml)

Ferrata lets programs on the Logos Execution Zone (LEZ) act on Ethereum facts without a trusted relayer
(RFP-021), and moves ETH and ERC-20 tokens between Ethereum and LEZ without linking the two sides (RFP-022). It is
the evidence for our proposal to Logos, [logos-co/rfp #257](https://github.com/logos-co/rfp/issues/257). Prototypes:
**not audited, not for production.**

## Live on the public LEZ testnet (v0.4.1) since 18 December 2026

Both halves run on LEZ's public testnet, `https://testnet.lez.logos.co` (LEZ v0.4.1), with the vault on Sepolia.
Every proof was real, not dev mode: RISC Zero 3.1.0, made on one PC of ours. The run's page, with every check and
its results: [docs/testnet041.md](docs/testnet041.md).

To see it now, run `python3 -I scripts/live-testnet041.py`: one page on 127.0.0.1 that reads both chains from
public endpoints. It shows the light client's newest Sepolia slot against two beacon APIs, the deposits, claims,
burns and releases, and the return leg. It needs no key and sends nothing. `--vault 2` shows the second vault, the
one with RISC Zero's verifier 3.2.0. GitHub makes both readings every six hours: the newest report is the summary of
the last [public-testnet run](https://github.com/rainbowpuffpuff/ferrata/actions/workflows/public-testnet.yml). To
move test funds across yourself, see [docs/guides/try-public-testnet.md](docs/guides/try-public-testnet.md).

| What ran | Result | Record |
|---|---|---|
| The light client (RFP-021) | Deployed immutable at LEZ block 22,192 (18 December, 21:03Z). `Init` from a Sepolia checkpoint at block 22,195. Our updater keeps it current, one unattended session every 2 hours. At 06:50Z on 24 December it had applied 65 updates; the newest finalized Sepolia slot was 11,862,496. | [testnet041-1](e2e/runs/testnet041-1/README.md) |
| An attestation | `Attest` at block 22,233 proves a vault's storage slots 0 and 1 against Sepolia block 12,365,129 | [testnet041-1](e2e/runs/testnet041-1/README.md) |
| Ethereum to LEZ (RFP-022) | Two deposits on Sepolia (0.01 ETH, 100 TUSD). `ImportRoot` at block 22,359 calls the light client's `Attest` and acts on its reply in the same transaction. Two private claims, a private transfer, a private burn and a public burn, all applied. | [testnet041-bridge-1](e2e/runs/testnet041-bridge-1/README.md) |
| LEZ to Ethereum, rule (A) | A checkpoint candidate, the wait of 39,660 s, a beacon, the `Echo` on LEZ, the finalisation. Then both burns released on Sepolia, 0.001 ETH each (blocks 12,373,807 and 12,373,808). Each replay was refused. | [testnet041-return-1](e2e/runs/testnet041-return-1/README.md) |
| Attack probes | Two bad `Attest` calls sent to the public program. Both were refused in their blocks, with codes 213 and 120. | [testnet041-probes-1](e2e/runs/testnet041-probes-1/README.md) |
| Freezes | Every freeze on both chains set, shown refusing, and lifted. One LEZ burn was refused inside block 25,288 (code 242, `FROZEN`). Nothing is left frozen. | [testnet041-freezes-1](e2e/runs/testnet041-freezes-1/README.md), [testnet041-freezes-2](e2e/runs/testnet041-freezes-2/README.md) |
| The crossings of 22 December | 18 more deposits on Sepolia (9 of 0.001 ETH, 9 of 100 TUSD), one `ImportRoot`, 18 private claims and 18 burns (17 private): 20 deposits, 20 claims and 20 burns in all. | [testnet041-volume-1](e2e/runs/testnet041-volume-1/README.md) |
| Their 18 releases | One rule (A) checkpoint over the 18 burns: the candidate, the wait, a beacon, the `Echo` on LEZ, the finalisation (24 December). Then all 18 released on Sepolia, each to its own address (blocks 12,401,091 to 12,401,108). All 20 burns are paid out. | [testnet041-return-2](e2e/runs/testnet041-return-2/README.md) |
| The second vault's round trip | On RISC Zero's verifier 3.2.0. One deposit on Sepolia, a private claim and a private burn on LEZ, one rule (A) checkpoint proven with RISC Zero 3.2.0, then 0.000997 ETH released on Sepolia (block 12,408,419, 25 December). Its replay was refused. | [testnet041-bridge-2](e2e/runs/testnet041-bridge-2/README.md), [testnet041-return-3](e2e/runs/testnet041-return-3/README.md) |
<!-- One row per later record, in the same form. -->

Where it is:

- **LEZ testnet:** `https://testnet.lez.logos.co`, zone `52a0e231…1bcb`.
- **Attestation program:** `A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj`, immutable, image `2a01b42b…e4c2`. Its
  Sepolia instance: `5a4db249…3aff79`.
- **Bridge program:** `4673TYrrsTfpSNBc7itUgcQoNR6eobosAh2tRraEecpg`, immutable, image `b6cafbf7…6c3c`.
- **Vault on Sepolia:**
  [`0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112`](https://sepolia.etherscan.io/address/0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112):
  rule (A), `deltaFloor` 39,660 s, RISC Zero's Groth16 verifier 3.1.0.
- **Second vault on Sepolia**, since 24 December:
  [`0xD29857FbC05f5F928015219C3dD4E2CA1c485d89`](https://sepolia.etherscan.io/address/0xD29857FbC05f5F928015219C3dD4E2CA1c485d89):
  the same rule, programs and wait, on RISC Zero's verifier 3.2.0. It paid its first release on 25 December.

Check it in two minutes from a clone. You need Python 3.11 and nothing else: no key, and nothing is sent.

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    e2e/runs/testnet041-return-1 --expect-delta 39660 --only config,updates
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    e2e/runs/testnet041-return-1 --expect-delta 39660 --only vault,deposits,seals,releases
```

The first reads the light client's configuration and every update back from the LEZ testnet and three beacon APIs.
The second reads the vault, the deposits, the four Groth16 seals and the releases from Sepolia; each seal passes the
vault's verifier and is refused once changed. On 22 December 2026, from an empty cache, they took 10.5 s and 37.7 s,
and all 6 checks passed ([results](docs/testnet041.md#results-2026-12-22-the-two-quick-checks)).

![The live view's top part: the light client's newest slot, equal at two beacon APIs; 20 deposits and 20 burns](docs/guides/live-testnet041-wide.png)

Taken at 06:55:24Z, 24 December 2026; the releases are further down the page.

Limits:

- **RISC Zero's advisory of 15 December 2026**
  ([GHSA-2hwm-f3w3-mqh4](https://github.com/risc0/risc0/security/advisories/GHSA-2hwm-f3w3-mqh4)): in RISC Zero
  3.1.0 and earlier, a prover can forge receipts of every kind. The fix is RISC Zero 3.2.0. The first vault checks
  proofs with verifier 3.1.0, the second with 3.2.0. LEZ v0.4.1 checks private transactions with risc0-zkvm 3.1.0,
  and no LEZ release has the fix (the newest is v0.4.1, of 30 November). Until LEZ moves too, a forged proof could
  release what either vault holds. That is test tokens only: 0.008049 Sepolia ETH and 103.4 TUSD in the first, and
  0.000003 Sepolia ETH in the second (25 December).
  - **Our side.** The run's four proofs, made again with 3.2.0, pass RISC Zero's own verifier 3.2.0 on Ethereum mainnet
    and Sepolia ([record](e2e/runs/risc0-3.2.0-1/README.md)). A vault cannot change its verifier, so we deployed a second
    vault on verifier 3.2.0 on 24 December ([record](e2e/runs/testnet041-bridge-2/README.md)). A deposit went through it
    to the LEZ testnet and back: it was released on 25 December against proofs of 3.2.0
    ([record](e2e/runs/testnet041-return-3/README.md)).
  - **LEZ's side** is for Logos to move; a draft pull request does it
    ([#1240](https://github.com/logos-blockchain/logos-execution-zone/pull/1240)). We tried the change ourselves, two
    version numbers and the lock file: on a local network LEZ then refuses a 3.1.0 proof and accepts a 3.2.0 one
    ([record](e2e/runs/zone-v041-standalone-risc0-3.2.0/README.md)), and the bridge's whole round trip works with both
    sides on 3.2.0 ([record](e2e/runs/zone-bridge-v041-risc0-32/README.md)).

  What is affected and what is not:
  [docs/security/risc0-advisory-2026-12-15/](docs/security/risc0-advisory-2026-12-15/README.md).
- **The return leg's committee** is the zone's 4 founding channel keys, with t = 3. The proposal asks for six keys in
  production.
- **Every account is ours:** the payers, the updater, the relayer, the depositors, the wallets, the burns'
  recipients, the watchers and the freeze authority.
- **Not audited.**

## For reviewers: four links

1. **The status, with counts:** [docs/requirements-status.md](docs/requirements-status.md). Of the 59 hard
   requirements of RFP-021 and the 68 of RFP-022, **54 and 59 are shown** under our strict rule; 4 and 8 in part,
   1 and 1 not yet, 0 and 0 wait on Logos (25 December 2026). Each row gives its reason, tests and evidence.
2. **Verify it from a clone:** [docs/VERIFY.md](docs/VERIFY.md). `python3 -I scripts/verify.py --all` runs
   the 175 quick offline checks, each naming the requirement rows it backs (about 20 minutes on a laptop; Python
   3.11, and Node or Foundry for a few, which skip without them); then `python3 -I scripts/verify.py --all --online`
   runs the 26 online checks, read-only.
3. **The public testnet run:** [docs/testnet041.md](docs/testnet041.md): the records, the one command that reads them
   back from public endpoints, what each check backs, and its results.
4. **The run records:** [docs/EVIDENCE.md](docs/EVIDENCE.md): every run and test, where it ran, whether its proofs
   were real, its record and the command that re-checks it; [What has run](#what-has-run) below picks the main ones.

Our own public LEZ v0.4.0-rc3 network still serves its [testers' page](https://54-156-116-24.sslip.io/testers/),
but its LEZ RPC did not answer on 22 December 2026 (`getLastBlockId`: no answer in 25 s, at 11:24Z). Its runs are
rows 234, 237, 238, 248, 250 and 271 of [docs/EVIDENCE.md](docs/EVIDENCE.md), among others.

## What it is

- **An attestation primitive** (RFP-021): a LEZ program that checks Ethereum sync-committee signatures itself and
  keeps a write-once record of every finalized header it accepts. Any LEZ program can prove an account, a storage
  slot or an event log against such a record inside its own transaction.
- **A bridge** (RFP-022): an Ethereum vault that escrows ERC-20s and ETH in fixed denominations. LEZ mints the
  wrapped token against a deposit verified through the primitive. The vault releases against a LEZ burn verified by
  a zero-knowledge proof on Ethereum. On the default path nothing public on either chain links a deposit to its mint
  or a burn to its release, beyond token, denomination, time and the residual correlations the design lists.

Both parts live in this one repository and are tested against each other along the whole path: from a finalized
Ethereum header to a wrapped token on LEZ, and back to Ethereum.

## What has run

| What | Result | Where it ran | EVIDENCE rows |
|---|---|---|---|
| Both halves on the public LEZ testnet | The light client kept current, an attestation, the inbound leg, the return leg under rule (A), probes, freezes and 18 more crossings ([above](#live-on-the-public-lez-testnet-v041-since-18-december-2026)) | LEZ's public testnet (v0.4.1); Sepolia | [334–339, 341](docs/EVIDENCE.md) |
| The mini-app inside Logos Basecamp | The whole round trip, the admin's session and the recovery in a second, empty Basecamp, clicked with real proofs and with Logos modules only: no service of ours beside them; the release sent by our relayer module, every Ethereum send approved in Logos's own app. In another session, the network's relayer paid the LEZ fees | one headless Basecamp; a LEZ v0.4.1 sequencer we ran; an anvil fork of Sepolia | [364, 356, 360](docs/EVIDENCE.md) |
| SPEL's released v0.8.1, unmodified | The attestation program's IDL from its source, the bridge's from a copy with one tuple named: 0 differences from ours. It decodes all 157 messages sent to the two programs on the public testnet. | LEZ v0.4.1's crates; the messages read from the public testnet | [333](docs/EVIDENCE.md) |
| The light-client core | 52 of 52 official `sync` cases, Altair to Gloas; 33 of them step by step against Helios | laptop CPU, CI | [1](docs/EVIDENCE.md) |
| The light client kept running ([the lab](lez/lab/README.md)) | Two instances following Sepolia and mainnet, unattended, eight days; each session's roots equal a second beacon provider's | a LEZ v0.4.0-rc1 sequencer we run | [21](docs/EVIDENCE.md) |
| The round trip, live on Sepolia | Ethereum to LEZ and back on the final programs, one public and one private crossing each way | Sepolia; a LEZ devnet we ran | [91, 92](docs/EVIDENCE.md) |
| The round trip on LEZ v0.4.0-rc3, live on Sepolia | 13 transactions, real proofs, verify 14 of 14 | Sepolia; an rc3 zone we ran | [141, 142](docs/EVIDENCE.md) |
| The return leg with several sequencers | The bridge program on a zone of four sequencers, its rule (B) checkpoint proven into the vault, and a key rotation | a zone we ran; a local anvil | [100, 101](docs/EVIDENCE.md) |
| The privacy gate on real proofs | 20 users' round trip, every private claim, burn and release proven; an adversary pairing each side | one L4 GPU and CPUs on Modal | [89](docs/EVIDENCE.md) |
| The reproduction container | Five checks and the rebuild of all 14 guest programs against [`docs/image-ids.md`](docs/image-ids.md): 5 of 5 | Modal; Docker on a fresh x86-64 machine | [90](docs/EVIDENCE.md) |

The longer table of 21 December, with the v0.3.1 run on the public testnet of 19 November:
[docs/components.md](docs/components.md#runs-in-full-the-readmes-table-of-21-december-2026).

## Check it yourself

Commands run from the repository root. `scripts/verify.py` and its checks (Python's standard library only) are link
2 above; `--list` lists them. The light-client core on the official consensus vectors and real mainnet and Sepolia data (Rust, with curl and tar
for the vectors; 163 tests in 25 binaries, under two minutes on a 16-core machine):

```sh
scripts/fetch-vectors.sh && cargo test --workspace --locked
```

Five checks and the rebuild of all 14 guest programs, in a container with every toolchain pinned (Docker on x86-64;
a 10 GB image, half an hour on 16 CPUs): `scripts/reproduce/run.sh`. The vault's suite and the larger jobs (`just
m0`, `just bench`, `just release`) need RISC Zero's toolchain and Foundry:
[docs/guides/quickstart.md](docs/guides/quickstart.md).

## Architecture in brief

```text
Ethereum                                                 LEZ
beacon chain: finality updates ---- anyone submits ----> attestation program: checks the sync
                                                         committee's signatures, writes a record
                                                         of each finalized header
                                                           | accounts, storage slots, event logs,
                                                           v proven against a record
FerrataVault: a deposit, in a ----- deposit root ------> bridge program: ImportRoot, then a claim
fixed denomination, with a                               mints the wrapped token (private by
commitment                                               default, a write-once nullifier)

FerrataVault: a candidate <-------- checkpoint proof --- a burn (a write-once note) in a LEZ block;
checkpoint, final after a           (Groth16)            the checkpoint program re-hashes the
wait; releases against the                               blocks, collects the burns, checks
checkpoint's burn root                                   finality by rule (B) or rule (A)
```

**Ethereum to LEZ** rests on Ethereum's sync committee: anyone can submit light-client updates, and they stand or
fall on their signatures ([design note](docs/design/attestation.md)).

**LEZ to Ethereum** rests on the honesty of the zone's sequencers, because LEZ v0.4 offers an outside verifier
nothing stronger. Finality is checked by rule (B), t of n of the zone's sequencers attest (the proposed rule), or by
rule (A), support inferred with a beacon and a wait (the fallback, which the public testnet run uses). Watchers can
cancel a candidate checkpoint before it is final ([design note](docs/design/bridge.md); [docs/trust.md](docs/trust.md)).

## On Sepolia

| Vault | Verifier | Used by |
|---|---|---|
| [`0x1f4ee38C…7112`](https://sepolia.etherscan.io/address/0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112), 18 December 2026 | RISC Zero 3.1.0 | the public LEZ testnet run |
| [`0x19499061…2787`](https://sepolia.etherscan.io/address/0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787), 23 November 2026 | RISC Zero 3.1.0 | our rc3 network |
| four vaults of November 2026 (one v3, three v5) | our deployment of 3.0.0 | the runs of EVIDENCE rows 26, 41, 91 and 142; every release and deposit cap zero since 21 November (row 154) |

Both 3.1.0 vaults are in the range of RISC Zero's advisory of 15 December 2026. The runs and what each check proves:
[docs/sepolia.md](docs/sepolia.md); the note of 21 November on the 3.0.0 verifier:
[docs/security/risc0-groth16-advisory-2026-11-21/](docs/security/risc0-groth16-advisory-2026-11-21/README.md).

## Components and their status

| Component | Status |
|---|---|
| [Light-client core](crates/ferrata-core/README.md) and [guest benchmarks](bench/README.md) | built and tested; measured |
| [Attestation program](lez/RESULTS.md) and its [CLI](lez/ATTEST-CLI.md) | prototype; on the public LEZ testnet since 18 December 2026 |
| [Bridge program](lez/BRIDGE-RESULTS.md) | prototype; on the public LEZ testnet since 18 December 2026 |
| [Vault](vault/README.md) | prototype; deployed on Sepolia |
| [Bridge core and release proof](bridge/README.md), [checkpoint program](checkpoint/README.md) | prototype; real proofs, verified on Sepolia |
| [Command-line tool](cli/README.md), [relayer](docs/guides/operator-guide.md#6-the-relayer-and-the-wrapper), [updater](lez/updater/README.md), [watchers' `monitor`](monitor/README.md), [rule (B) attestor](checkpoint/attestor/README.md) | prototypes; the tool, the relayer and the updater ran on the public testnet |
| [Logos modules](modules/RESULTS.md) and the [mini-app](modules/ferrata_bridge_ui/RESULTS.md) | built; run in a headless Logos Core and in Basecamp |
| [IDL](idl/README.md) | built; SPEL v0.8.1 generates both (the bridge's from a copy with one tuple named) |
| [GPU proving](gpu-prover/RESULTS.md), [privacy suite](docs/privacy/RESULTS.md), [finality-rule analysis](docs/design/finality-rule/LEMMA.md) | measured; a simulator for the analysis |
| [Round trip in CI](e2e/ci/README.md), [return leg end to end](e2e/README.md), [admin view](admin/README.md), [release engineering](docs/release-engineering.md) | run in GitHub Actions; run; read-only; release 0.1.0-rc.1 |

Each component's description, where it ran, its EVIDENCE rows and its re-check command:
[docs/components.md](docs/components.md).

## Documentation

| To | Read |
|---|---|
| see every result, with the command that re-checks it | [docs/EVIDENCE.md](docs/EVIDENCE.md) |
| re-check every claim from a terminal | [docs/VERIFY.md](docs/VERIFY.md); every component's command-line path: [docs/cli-coverage.md](docs/cli-coverage.md) |
| check the earlier Sepolia round trips yourself | [docs/guides/verify.md](docs/guides/verify.md), [docs/sepolia.md](docs/sepolia.md) |
| find where each RFP requirement is met, and its status | [docs/traceability.md](docs/traceability.md), [docs/requirements-status.md](docs/requirements-status.md) |
| see every component, where it ran and its re-check command; the v0.3.1 ports and the earlier runs in full | [docs/components.md](docs/components.md) |
| read the design | [attestation](docs/design/attestation.md), [bridge](docs/design/bridge.md), [what LEZ v0.4 decides](docs/design/lez-v0.4-findings.md) |
| know who is trusted for what | [docs/trust.md](docs/trust.md) |
| use an Ethereum fact inside a LEZ program's own transaction, by a public call or a private read | the [consumer guide](docs/guides/consumer-guide.md) |
| move ETH or a registered ERC-20 between Ethereum and LEZ, or wire those flows into a Logos module | the [user guide](docs/guides/user-guide.md) |
| operate the updater, the root importer, the checkpoint prover and relayer, or a watcher | the [operator guide](docs/guides/operator-guide.md) |
| stand up an independently configured deployment | the [deployer guide](docs/guides/deployer-guide.md) |
| see what is not built yet | [Specified but not built](#specified-but-not-built) |

Every document, one line each, with the design notes, the trust and performance documents and the reviews:
[docs/README.md](docs/README.md).

## Specified but not built

The design notes specify these; there is no code for them here. In short; in full, with what exists beside each:
[docs/not-built.md](docs/not-built.md).

- **The bridge program on LEZ:** a transfer that credits a private recipient privately, the admin's own handover,
  the switch to a v0.4 token program when one is released. (The nullifier and holder accounts keyed by the
  configuration, which close the two tenant-isolation issues of 18 November, [row 136](docs/EVIDENCE.md), are in the
  bridge program since milestone B1, [row 183](docs/EVIDENCE.md), which our rc3 network and the public LEZ testnet
  run. The program of the November live runs keeps both issues, [row 143](docs/EVIDENCE.md).)
- **The attestation program:** consumers bound to the root id; a cost for forging a record (bonded backing a consumer
  can require, or anchoring to Ethereum's FFG finality: [docs/trust.md](docs/trust.md) §2.2, design only). Chains of
  EIP-2935 hops ([row 145](docs/EVIDENCE.md)) and the F.8 full-diff test ([row 152](docs/EVIDENCE.md)) are built.
- **Rule (B):** the watchers' `monitor` reading attestations.
- **Daemons:** the updater beside A3's adversary within our own limit on a running sequencer (honest refused / applied gas 0.53 against 0.10;
  without the adversary it is met, [row 361](docs/EVIDENCE.md)). The relayer's, `monitor`'s and the attestor's
  modules reach LEZ through `lez_core` and Ethereum through `eth_rpc_module`, in one headless Logos Core beside a LEZ
  v0.4.1 zone we ran ([row 355](docs/EVIDENCE.md)).
- **Logos modules:** Ethereum transactions through Logos Core's own modules beyond anvil (on anvil the two daemons'
  sends and the bridge module's user and admin sends go through Logos's send stack, inside Basecamp too), LEZ through an
  unpatched `lez_core` for the bridge and attestation modules (the bridge module's wallet session and, patched, the
  attestation module's reads and sends go through it; the three daemons' modules use it unpatched, row 355), verified reads beyond the attestation module's.
- **All off-chain software as Logos modules:** the user's and the admin's side needs Logos modules only
  ([row 364](docs/EVIDENCE.md)), and so do the checkpoint's prover and rule (A)'s collector
  ([row 365](docs/EVIDENCE.md)). A claim or burn whose LEZ fee the network's relayer pays still goes through a stand-in
  service ([row 360](docs/EVIDENCE.md)).
- **Logos Blockchain 0.3.5-rc.1:** the bridge and a t-of-n checkpoint over a zone of several sequencers on it, Logos's
  devnet itself, and a Bedrock era change ([rows 129, 130, 206](docs/EVIDENCE.md)).
- **From the v3 specification:** rule (A)'s Δ_g of 3 h when participation is partial.

## Not audited. Not for production.

No part of this repository has been audited. A security review by an agent in a separate context (11 November 2026)
is not an audit. Slither, Aderyn, Halmos, cargo-audit, cargo-deny and fuzzing are tooling, not an audit. The audit is
planned for the code the proposal would deliver. Everything deployed is on test networks, with test tokens, and runs
on RISC Zero 3.1.0 or older, which the advisory of 15 December 2026 covers
([note](docs/security/risc0-advisory-2026-12-15/README.md)). To report a vulnerability: [SECURITY.md](SECURITY.md).

## Licence

MIT OR Apache-2.0, at your option ([LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE)), for
every directory, the imported ones included.

## How it was built

The code, the tests and the documents were drafted with coding agents (Claude Code) under the author's
design, decision log and acceptance tests; every commit was made with them.
[docs/how-it-was-built.md](docs/how-it-was-built.md) tells how, and what the commit trailers, the agents'
reviews and the author's own review do and do not cover.
