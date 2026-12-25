# Ferrata on the public LEZ testnet (v0.4.1): re-check the run yourself

The run has four records:

- `e2e/runs/testnet041-1/`: the attestation instance (run-021), the Sepolia light client on LEZ.
- `e2e/runs/testnet041-bridge-1/`: the bridge's inbound leg, the transfer and the burns (run-022).
- `e2e/runs/testnet041-probes-1/`: the attack probes sent to the public deployment.
- `e2e/runs/testnet041-return-1/`: the return leg under rule (A): checkpoint candidate, wait, beacon, Echo, support,
  finalisation and both releases on Sepolia; no key of ours can release anything (its README has every step and refusal).

Two more records check the deployment's freezes:

- `e2e/runs/testnet041-freezes-1/`: every freeze of the deployment on both chains, each set, shown refusing, and
  lifted (2026-12-21). On Sepolia: the vault's deposits, releases, checkpoints, ETH deposits, ETH releases and a
  watcher's pause (refusals as eth_calls). On LEZ: the bridge's mints and burns of the configuration and of ETH
  (refusals by the CLI before sending and by the program's `Gate::admit`; none in a block). Nothing is left frozen.
  Re-check it with the bridge record: `python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-freezes-1
  e2e/runs/testnet041-bridge-1 --expect-delta 39660`.
- `e2e/runs/testnet041-freezes-2/`: a LEZ freeze refusal inside a block (2026-12-21). With burns of the configuration
  frozen, the recipient's public burn of 0.001 ETH was sent anyway: block 25,288 holds it as a failed receipt, exit
  code 242 `FROZEN`, its fee (1,067,160 LEZ units) charged to the recipient, the holding unchanged. The freeze was
  then lifted and nothing is left frozen; no burn was sent after it, so the 0.001 ETH stays in the recipient's public
  holding. Re-check it with the bridge record: `python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-freezes-2
  e2e/runs/testnet041-bridge-1 --expect-delta 39660`.

Two more records hold 18 more crossings and their releases:

- `e2e/runs/testnet041-volume-1/`: 18 more crossings (2026-12-22). On Sepolia, 18 deposits (9 of 0.001 ETH, 9 of
  100 TUSD; blocks 12,389,292 to 12,389,311). On LEZ, one `ImportRoot` over all 20 leaves (block 26,549), 18 private
  claims and 18 burns (17 private, 1 public; blocks 26,419 to 26,655), 43 LEZ transactions in all. With the bridge
  record's, that is 20 deposits, 20 claims and 20 burns. Their releases are the next record. Every account
  in it is ours. Re-check it with the bridge record: `python3 -I scripts/verify-testnet041.py
  e2e/runs/testnet041-volume-1 e2e/runs/testnet041-bridge-1 --expect-delta 39660`.
- `e2e/runs/testnet041-return-2/`: the 18 burns' releases (23 Dec to 24 Dec). One checkpoint under rule (A) over LEZ blocks 22,449 to
  26,636: the candidate, the wait, a beacon, the `Echo` on LEZ, the finalisation (Sepolia block 12,401,080). Then 18
  releases, each to its own address (blocks 12,401,091 to 12,401,108). All 20 burns are now paid out. Re-check it: `python3 -I
  scripts/verify-testnet041.py e2e/runs/testnet041-return-2 e2e/runs/testnet041-volume-1 e2e/runs/testnet041-bridge-1
  --expect-delta 39660 --only seals,releases`.

Two records are of a second vault on Sepolia, on RISC Zero's verifier 3.2.0, for the same bridge program and light client on LEZ:

- `e2e/runs/testnet041-bridge-2/`: the vault (2026-12-24), deployed in 7 transactions (Sepolia blocks 12,403,494 to 12,403,504), a deposit of
  0.001 ETH, and on LEZ its `Init`, `Register`, `ImportRoot`, a private claim and a private burn (blocks 28,861 to 28,899).
- `e2e/runs/testnet041-return-3/`: that burn's release (25 December). One checkpoint under rule (A), proven with RISC Zero 3.2.0: the candidate, the
  wait, a beacon, the `Echo` on LEZ, the finalisation (Sepolia block 12,408,406); then 0.000997 ETH released to a fresh address (block 12,408,419).

It is another vault, so re-check these two apart from the records above: `python3 -I scripts/verify-testnet041.py
e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-2 e2e/runs/testnet041-return-3 --expect-delta 39660`.

<!-- Later records: one line each, in the same form. -->

One command re-checks the first four records from public endpoints only. It needs no key and sends no transaction:

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    e2e/runs/testnet041-probes-1 e2e/runs/testnet041-return-1 --expect-delta 39660 --binaries DIR
    # DIR holds ferrata_lez.bin and ferrata_bridge.bin (optional, see below)
```

The latest results are under [Results (2026-12-24): all eight records](#results-2026-12-24-all-eight-records): 16 of the 16 checks pass.
Those over the second vault's records are under [Results (2026-12-25): the second vault's records](#results-2026-12-25-the-second-vaults-records): 15 of the 16 pass; 1 waits for LEZ to mark blocks Finalized.
The results over the first seven records are under [Results (2026-12-22): all seven records](#results-2026-12-22-all-seven-records). Two
quick checks, each under a minute, are under
[Results (2026-12-22): the two quick checks](#results-2026-12-22-the-two-quick-checks). The results over the first six
records are under [Results (2026-12-22): all six records](#results-2026-12-22-all-six-records), over the four records
under [Results (2026-12-21)](#results-2026-12-21). The first results, from before the return leg ran, are under
[Results (2026-12-19)](#results-2026-12-19).

- It reads the LEZ testnet RPC (`https://testnet.lez.logos.co`), three Sepolia RPCs and three Sepolia beacon APIs
  (the first three of each in `scripts/pubnet-endpoints.json`), and the Logos Blockchain explorer. Each can be
  replaced: `--lez`, `--sepolia-rpc` (repeat it), `--beacon` (repeat it), `--explorer`.
- It sends at most 2 requests a second to each host (`--rate`). It reads LEZ blocks in ranges that halve after an
  error, such as the RPC's 10 MiB cap (`-32008 Response is too big`), and grow back after 4 clean reads (at most
  1,024 blocks). Finalized blocks are cached on disk (`--cache`, default `.scratch/verify-testnet041`).
- `--binaries DIR` adds one check. The program's ELF is read from the chain and rebuilt into a RISC Zero binary with
  the reference binary's kernel. The result must equal the reference byte for byte, and `r0vm --id` must give the
  header's image id. Without it, the chain's ELF is still compared with the `elf_sha256` column of
  `lez/results/v0.4.1/ids-v0.4.1.tsv`. `r0vm` 3.1.0 comes from `PATH` or `--r0vm`.
- Exit code: 0 when no check fails; 1 when one fails. `--strict` also counts PENDING (for example, a block not yet
  Finalized: LEZ finality lags about 8 hours) and SKIP as failures. `--json FILE` writes every result.
- `--only ID[,ID]` and `--skip ID[,ID]` select checks. An unknown id or an empty selection is an error.

## What each check backs

The ids of the requirement rows are those of `docs/requirements-status.md` (`scripts/verify.py` names them the same
way).

| check | what it re-checks, from public data | rows |
|---|---|---|
| `network` | The RPC serves zone `52a0e231…`, channel `04…04` and the privacy circuit `d56f31b3…` | RFP-021 F.7, S.1; RFP-022 S.1 |
| `program` | The attestation header `A7KT5gkK…` exists and is immutable. Its image id is the v0.4.1 row of `docs/image-ids.md` and of `ids-v0.4.1.tsv`. Its segments hold the ELF of that row. With `--binaries`, `r0vm --id` of that ELF gives the same id. | RFP-021 VS.3, F.13, S.1 |
| `bridge-program` | The same for the bridge header `4673TYrr…` | RFP-022 Sec.8, S.1 |
| `recorded-txs` | Every LEZ transaction of the record is in the block it names, with its outcome and its signers | RFP-021 F.1, F.2, F.11, P.3 |
| `config` | The instance id is recomputed from the Init's configuration and checkpoint. The configuration equals what three beacon APIs serve (spec and genesis). | RFP-021 F.9, F.10, F.14 |
| `checkpoint` | The checkpoint is the canonical block at its slot, and finalized, at three beacon APIs | RFP-021 F.9, F.10, F.14 |
| `updates` | Every update transaction on the instance in the scanned blocks is counted. The counter = 1 + the applied Finishes. The store's finalized slot = the newest of the checkpoint's and the updates' finalized slots. | RFP-021 F.1, F.2, F.11, P.3 |
| `roots` | Each applied update's finalized root is the canonical root of a public beacon API | RFP-021 F.2, VS.5 |
| `attestation` | Each attestation's proof verifies against the Sepolia block's state root, read from two RPCs, and its values are the slots' values. The Attest transaction was applied. | RFP-021 F.3, F.5 |
| `vault` | The vault's immutables and rule (A) mode, its images and `deltaFloor` (`--expect-delta`), and `lezConfigId` recomputed with fork digest `c0ec1cf2…`. Its verifier is RISC Zero 3.1.0's Groth16 verifier behind its emergency stop. | RFP-022 Sec.8, F.15, Sec.2, R.8 |
| `deposits` | Every deposit transaction of the record: applied, with the vault's Deposit event | RFP-022 F.1, F.2 |
| `bridge-lez` | Every LEZ transaction of the bridge record (claims, transfers, burns) was applied. Each nullifier was spent exactly once in the scanned blocks. | RFP-022 F.3, F.4, R.3 |
| `seals` | The checkpoint's and the releases' seals pass the vault's verifier (`eth_call`). A changed seal is refused. | RFP-022 F.7, Sec.2, Sec.3 |
| `releases` | The vault's candidate and Release events; each release nullifier is spent | RFP-022 F.7, Sec.3, R.3 |
| `finality` | Each recorded LEZ transaction's block is now Finalized with the recorded hash. If not yet, PENDING. | RFP-021 S.1, F.1; RFP-022 S.1 |
| `l1-inscription` | The run's LEZ blocks are inscribed byte for byte in channel `04…04` of the Logos Blockchain (its explorer; at most `--l1-max` blocks) | RFP-021 S.1; RFP-022 S.1 |

## The leak scan

```sh
R=$(echo e2e/runs/testnet041-{1,bridge-1,probes-1,return-1,freezes-1,freezes-2,volume-1,return-2})
python3 -I scripts/leakscan-testnet041.py $R [--keys KEYS_DIR --day1 ferrata-day1]...
```

A token's address is a shared constant, also with the zeros that surround it in a transaction: it says which token moved,
which is public by design, and nothing else.

The vault's logs come from `eth_getLogs`, trying each Sepolia endpoint in turn (some public ones have pruned old
logs). If none serves them, they come from the receipts of the record's transactions, and the output says so.

It collects every public byte of the run: the LEZ transactions of the run's accounts and programs, their blocks
(which are what the Logos Blockchain inscribes), and the Sepolia transactions and vault logs. Then it looks for links.

- It searches each deposit's identifiers in each claim, and each burn's identifiers in each release, in both
  directions. An identifier is any 32-byte string or 20-byte address. Allowed: the shared public constants, and
  values too uniform to identify anything (amounts, small numbers, padding).
- It reports the Sepolia addresses of deposits found in LEZ bytes, and public LEZ signers reused across claims or
  burns.

It also checks for secrets:

- `ferrata-day1 secrets-check` compares the run's key files with the public bytes. The tool reads the keys itself and
  prints only file names.
- Values in the record's files under secret-like names are searched too. A hit prints only a SHA-256 prefix, never
  the value.

Exit 0: clean. 1: a link or a secret is public. 2: a part could not run. The output says which part.
`scripts/test_leakscan_testnet041.py` plants a link and checks that the scan finds it.

## Attack probes

`scripts/probes-testnet041.sh plan` lists the probes, the refusal each expects and its cost. `rehearse` runs every
refusal through LEZ v0.4.1's executor on this PC with the deployed programs' images. This covers the RFP-021 central
adversarial test (a fabricated chain, a forged committee, forged participation, forged finality), a replayed claim
(ALREADY_CLAIMED) and a burn beyond holdings (INSUFFICIENT_BALANCE).

`sign` and `send` cover the probes that go to the public testnet: an Attest against the wrong slot, and one against
the wrong block. Each probe is signed only after the program's own function refuses it locally. Sending needs
`FERRATA_TESTNET_SEND=yes` and `PROBES_ACCEPT_COST=yes`. The script keeps its own folder (`PROBES`: its follower's
ledger, the signed probes, the proofs). It never uses run-021's state. `FERRATA_DAY1_MAX_FEE_CAP` (default
100,000,000) caps what one probe can be charged. `inspect` reads the payer's balance and nonce. Sign, send and check
one probe at a time, because each is signed at the payer's next nonce. The return leg's probes (rule A, Sepolia,
`eth_call` only) are `out/rulea/bin/probes-public.sh`.

Both attestation probes were sent on 2026-12-19, and both were refused. The record is
`e2e/runs/testnet041-probes-1/` (see [Results](#results-2026-12-19)).

## Results (2026-12-25): the second vault's records

At 11:34Z on 2026-12-25 the verifier was run over the light client's record and the second vault's two: `python3 -I scripts/verify-testnet041.py
e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-2 e2e/runs/testnet041-return-3 --expect-delta 39660`.
It sent no transaction. Result: **16 checks, 15 PASS, 0 FAIL, 1 PENDING, 0 SKIP** (exit 0).

- `vault`: its verifier is RISC Zero 3.2.0's Groth16 verifier behind its emergency stop; its configuration, images and
  starting state are those of its record.
- `seals`: three seals (the candidate's, the finalisation's and the release's), each accepted by the vault's own verifier,
  each refused with a changed byte, each the one in its Sepolia transaction.
- `releases`: the candidate and the release, the release's nullifier spent.
- `finality`: 151 of the 152 recorded transactions are in Finalized blocks, with their recorded hashes;
  the last one, the `Echo`, waits: LEZ marks a block Finalized about eight hours after it.

`python3 -I scripts/verify.py testnet041-second-vault-online` runs the same command as one online check of `scripts/verify.py`.

## Results (2026-12-24): all eight records

At 06:55Z on 2026-12-24 the verifier was run over all eight records: `python3 -I scripts/verify-testnet041.py` with the
eight record folders, `--expect-delta 39660` and `--l1-max 12`, without `--binaries`. It sent no transaction. Result:
**16 checks, 16 PASS, 0 FAIL, 0 PENDING, 0 SKIP** (exit 0).

- The LEZ RPC was at block 28,405.
- `recorded-txs`: 125 recorded LEZ transactions, each at its recorded block with its recorded outcome and signers.
- `updates`: in blocks 22,180 to 28,405 the instance had 1 Init, 1 Adopt, 65 Opens and 65 applied Finishes. `roots`: each of
  the 65 finalized roots is a public beacon API's canonical root.
- `deposits`: all 20 deposits succeeded. `bridge-lez`: the records name 152 LEZ transactions, 56 of them to the bridge
  program; the 336 nullifiers of their private actions were each spent exactly once.
- `seals`: 24 seals (four checkpoint proofs, 20 releases), each accepted by the vault's own verifier, each refused with a
  changed byte, each the one in its Sepolia transaction.
- `releases`: the two candidates and all 20 releases, each release's nullifier spent.
- `finality`: all 277 recorded transactions are in Finalized blocks, with their recorded hashes; the 86 that were pending on 22 December
  are among them.
- `l1-inscription`: the first 12 of the run's LEZ blocks are inscribed byte for byte in channel `04…04`.
- Requests: 301 to the LEZ RPC; 414 to three Sepolia RPCs; 80 to three beacon APIs; 12 to the explorer.

**Leak scan**, run at 07:05Z over the eight records with the command [above](#the-leak-scan) and `--keys` for the bridge's
keys and its role keys: **CLEAN**.

- It kept 304 LEZ transactions of the run's accounts and programs (blocks 22,130 to 28,415), 84 Sepolia transactions and
  100 vault logs.
- Sides: 20 deposits, 24 claim-side transactions, 28 burn-side transactions, 20 releases. It compared 2,080 pairs, deposit
  to claim and burn to release, and found 0 links.
- None of the 22 keys is in the 685 public files: the bridge's 10 and its 2 role keys in the scan, the light client's 10
  with the same tool right after it.

`python3 -I scripts/verify.py testnet041-online` runs the same command over the eight records as one online check of
`scripts/verify.py`. It fails if any of the verifier's checks fails; PENDING and SKIP are listed.

## Results (2026-12-22): all seven records

At 17:28Z on 2026-12-22, from an empty cache, the verifier was run over all seven records:
`python3 -I scripts/verify-testnet041.py` with the seven record folders, `--expect-delta 39660` and `--l1-max 12`,
without `--binaries`. It sent no transaction. Result: **16 checks, 15 PASS, 0 FAIL, 1 PENDING, 0 SKIP** (exit 0) in
295 s.

- The LEZ RPC was at block 26,702.
- `recorded-txs`: 125 recorded LEZ transactions, each at its recorded block with its recorded outcome and signers.
- `updates`: in blocks 22,180 to 26,702 the instance had 1 Init, 1 Adopt, 46 Opens and 46 applied Finishes; its counter
  is 47, its finalized slot 11,851,712. `roots`: each of the 46 finalized roots is a public beacon API's canonical root.
- `deposits`: all 20 deposits succeeded (the bridge record's 2 and the 22 December record's 18).
- `bridge-lez`: the records name 151 LEZ transactions, 55 of them to the bridge program. Each was applied, but for the
  burn the freeze refused, which reverted as recorded. The 336 nullifiers of their private actions were each spent
  exactly once in blocks 22,180 to 26,702.
- `seals` and `releases`: the four seals and the two releases of 20 December, as before. The 18 burns of 22 December
  have no release yet.
- `finality` is PENDING: 190 of 276 recorded transactions are in Finalized blocks, with their recorded hashes (the six
  earlier records had 190 of 190 at 11:42Z). The other 86 are the 22 December record's 43 transactions, each counted
  twice (as a stage file and as a bridge transaction), in blocks 26,419 to 26,655. They were still Pending: LEZ
  finality lags about 8 hours.
- `l1-inscription`: the first 12 of the run's LEZ blocks (22,180 to 23,031) are inscribed byte for byte in channel
  `04…04`. A second run at 17:36Z checked the 22 December record's blocks alone (`--only l1-inscription --l1-max 100`
  with the volume and bridge records): all 42 of them, 26,419 to 26,655, are inscribed byte for byte (PASS, 7.6 s).
- Requests: 311 to the LEZ RPC; 226 to three Sepolia RPCs; 61 to three beacon APIs; 11 to the explorer.

## Results (2026-12-22): the two quick checks

Each command below was run once at 11:23Z on 2026-12-22, from an empty cache, on one PC. Each sent no transaction.
The times are wall-clock times, including Python's start; they depend on the network and the public endpoints.

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    e2e/runs/testnet041-return-1 --expect-delta 39660 --only config,updates
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    e2e/runs/testnet041-return-1 --expect-delta 39660 --only vault,deposits,seals,releases
```

| command | result | wall time | requests | what it found |
|---|---|---|---|---|
| `--only config,updates` | 2 checks, 2 PASS | 10.5 s | 12 to the LEZ RPC, 2 to each of three beacon APIs | The instance `5a4db249…` has counter 44 = 1 (Init) + 43 applied Finishes, in blocks 22,180 to 26,414. Its finalized slot is 11,849,888 (09:37:36Z on 2026-12-22). |
| `--only vault,deposits,seals,releases` | 4 checks, 4 PASS | 37.7 s | 75 to publicnode's Sepolia RPC, 53 to ethpandaops', 1 to nodies' | The vault (24,490 bytes of code) is in rule (A) mode with `deltaFloor` 39,660, nMin 4, tMin 3. Its verifier is RISC Zero's Groth16 verifier 3.1.0 at `0x119e2a7f…` behind the stop `0xb92327a7…` (no owner, not tripped). Both deposits succeeded. The 4 seals of 260 bytes pass the verifier, and each is refused once changed. The candidate and both releases are on the vault. |

## Results (2026-12-22): all six records

At 11:42Z on 2026-12-22, the verifier was run over all six records: `python3 -I scripts/verify-testnet041.py` with the
six record folders, `--expect-delta 39660` and `--l1-max 12`, without `--binaries`. It sent no transaction. Result:
**16 checks, 16 PASS, 0 FAIL, 0 PENDING, 0 SKIP** (exit 0) in 184 s.

- The LEZ RPC was at block 26,432.
- `updates`: in blocks 22,180 to 26,432 the instance had 1 Init, 1 Adopt, 44 Opens and 43 applied Finishes; its counter
  is 44. `roots`: each of the 43 finalized roots is a public beacon API's canonical root.
- `bridge-lez`: the records name 108 LEZ transactions, 18 of them to the bridge program. Each was applied, but for the
  burn the freeze refused, which reverted as recorded. The 70 nullifiers of their private actions were each spent
  exactly once in the scanned blocks.
- `finality`: all 190 recorded LEZ transactions are in Finalized blocks, with their recorded hashes.
- `l1-inscription`: 12 of the run's LEZ blocks (`--l1-max 12`) are inscribed byte for byte in channel `04…04`.
- Requests: 222 to the LEZ RPC; 156 to three Sepolia RPCs; 58 to three beacon APIs; 14 to the explorer.

## Results (2026-12-21)

The one command above was run at 00:40Z on 2026-12-21 (it ended at 00:42:51Z), against the four records as committed on branch testnet-041,
with `--binaries` (the reproducible `ferrata_lez.bin` and `ferrata_bridge.bin`) and `--l1-max 12`. It sent no
transaction and made at most 2 requests a second to each host (199 to the LEZ RPC, 126 to Sepolia RPCs, 41 to beacon
APIs, 12 to the explorer). Result: **16 checks, 16 PASS, 0 FAIL, 0 PENDING, 0 SKIP** (exit 0).

| check | result | what it found |
|---|---|---|
| `network` | PASS | Zone `52a0e231…`, channel `04…04`, privacy circuit `d56f31b3…`: LEZ v0.4.1's. Head at block 24,721. |
| `program` | PASS | `A7KT5gkK…`: immutable, image `2a01b42b…e4c2`; its 608,760-byte ELF rebuilds to the reference binary |
| `bridge-program` | PASS | `4673TYrr…`: immutable, image `b6cafbf7…6c3c`; its 613,828-byte ELF rebuilds to the reference binary |
| `recorded-txs` | PASS | 75 recorded LEZ transactions, each at its block with its outcome and signers (the probes' failed receipts included) |
| `config` | PASS | Instance `5a4db249…` is active and has applied 27 updates; its id was recomputed from its configuration and checkpoint. The store's finalized slot is 11,839,200. |
| `checkpoint` | PASS | Block `7862f04d…` at slot 11,824,448 is canonical and finalized at three beacon APIs |
| `updates` | PASS | Blocks 22,180 to 24,721: Init 1, Open 27, Finish 26, Adopt 1, all applied; counter 27 = 1 (Init) + 26 Finishes |
| `roots` | PASS | Each of the 26 finalized roots equals a public beacon API's canonical root |
| `attestation` | PASS | The Attest (block 22,233) proves vault `0x19499061…` slots 0 and 1 against the state root of Sepolia block 12,365,129, read from two RPCs |
| `vault` | PASS | `0x1f4ee38C…7112`: rule (A), `deltaFloor` 39,660 s, n_min 4, t_min 3, turn 900 s; `lezConfigId` recomputed; RISC Zero Groth16 3.1.0 behind its stop |
| `deposits` | PASS | 0.01 ETH (leaf 0, block 12,365,539) and 100 TUSD (leaf 1, block 12,365,543) |
| `bridge-lez` | PASS | 100 LEZ transactions named by the records read again, 10 of them to the bridge program, all applied; 63 nullifiers, each spent exactly once in blocks 22,180 to 24,721 |
| `seals` | PASS | 4 seals of 260 bytes each (checkpoint candidate, finalisation, release b1, release b2) pass the vault's verifier `0xb92327a7…528a` by `eth_call`, each equal to the seal in its Sepolia transaction (`0x29d0c607…`, `0xcaf9cc28…`, `0x4cd96857…`, `0xd2dc41db…`). A changed seal is refused each time. |
| `releases` | PASS | CandidateSubmitted (block 12,370,068); Release of 0.001 ETH in blocks 12,373,807 and 12,373,808, both nullifiers spent on the vault |
| `finality` | PASS | 175 of 175 recorded transaction mentions are in Finalized blocks, with the recorded hashes |
| `l1-inscription` | PASS | 12 of the run's LEZ blocks checked (`--l1-max 12`): each is inscribed byte for byte in channel `04…04` of the Logos Blockchain |

**Leak scan**, run at 00:43Z on 2026-12-21 over the four records with `--keys` for run-021's keys: **CLEAN**.

- It kept 126 LEZ transactions of the run's accounts and programs (blocks 22,130 to 24,724), 22 Sepolia transactions
  and 30 vault logs (from `eth_getLogs`).
- Sides: 2 deposits, 6 claim-side transactions, 3 burn-side transactions, 2 releases. It compared 36 pairs, deposit
  to claim and burn to release, and found 0 links.
- None of run-021's 10 keys is in the 274 public files.

Also checked on 2026-12-21, outside the scan: `ferrata-day1 secrets-check` for each of the 10 key folders of the run
and its rehearsals that hold LEZ keys, against the scan's 274 public files and each of the four records (50 runs):
none holds a key. The BIP-39 shape check finds no 12-word run in the four records.
`scripts/scrub_records.py --check-only`: none of the four records names the machine that made it.

**With the freezes record** (`testnet041-freezes-1`, made between 00:50Z and 01:12Z on 2026-12-21), the same command
over all five records at 01:40Z gave 15 PASS, 0 FAIL, 1 PENDING: `finality`, for the 4 LEZ freeze transactions only
(blocks 24,739 to 24,746, minutes old then; the first four records' 175 stay Finalized). The leak scan over the five
records at 01:46Z, with `--keys` for run-021's, run-022's and the bridge roles' keys: **CLEAN**, 52 pairs compared,
0 links, none of the 22 keys in the 293 public files. The freeze transactions' signers (the configuration's freeze
authority and run-022's payer) are the operator's, reported as notes.

## Results (2026-12-19)

The one command above was run at 14:04Z on 2026-12-19, against the three records as committed on branch
testnet-041-verify. It used `--binaries` with the reproducible `ferrata_lez.bin` and `ferrata_bridge.bin`, and
`--l1-max 12`. It sent no transaction and made 2 requests a second at most to each host. Result: **16 checks, 13
PASS, 0 FAIL, 3 PENDING, 0 SKIP** (exit 0).

| check | result | what it found |
|---|---|---|
| `network` | PASS | Zone `52a0e231…`, channel `04…04`, privacy circuit `d56f31b3…`: LEZ v0.4.1's |
| `program` | PASS | `A7KT5gkK…`: immutable, image `2a01b42b…e4c2`. Its 7 segments hold a 608,760-byte ELF, which rebuilds to the reference binary. |
| `bridge-program` | PASS | `4673TYrr…`: immutable, image `b6cafbf7…6c3c`. Its 7 segments hold a 613,828-byte ELF, which rebuilds to the reference binary. |
| `recorded-txs` | PASS | 23 recorded LEZ transactions, each at its block with its outcome and signers. This includes both probes: failed receipts, with the gas and fee the record names. |
| `config` | PASS | Instance `5a4db249…` is active and has applied 10 updates. Its id was recomputed from its configuration and checkpoint. |
| `checkpoint` | PASS | Block `7862f04d…` at slot 11,824,448 is canonical and finalized at three beacon APIs |
| `updates` | PASS | 9 Opens and 9 Finishes applied: counter 10 = 1 (Init) + 9 Finishes. The store's finalized slot was 11,829,472. |
| `roots` | PASS | Each of the 9 finalized roots equals a public beacon API's canonical root |
| `attestation` | PASS | The Attest (block 22,233) proves vault `0x19499061…` slots 0 and 1 against the state root of Sepolia block 12,365,129, read from two RPCs |
| `vault` | PASS | `0x1f4ee38C…7112`: 24,490 bytes. Its immutables are listed above. `lezConfigId` was recomputed, and `attestationRootId` binds the attestation program and its instance. The verifier is RISC Zero Groth16 3.1.0, behind its stop, which has no owner and has not been tripped. |
| `deposits` | PASS | Two deposits, both applied: 0.01 ETH (leaf 0, block 12,365,539) and 100 TUSD (leaf 1, block 12,365,543) |
| `bridge-lez` | PASS | The bridge record's LEZ transactions were applied. Each nullifier of their private actions was spent exactly once in blocks 22,180 to 23,033. |
| `seals` | PENDING | The return leg has not run yet, so the record holds no checkpoint or release seal |
| `releases` | PENDING | Same reason: no checkpoint candidate or release yet |
| `finality` | PENDING | 66 of the 70 recorded transaction mentions are in Finalized blocks. The 4 that are not are the two probes (blocks 23,029 and 23,031, each named twice), sent minutes before. LEZ finality lags about 8 hours. |
| `l1-inscription` | PASS | 12 of the run's LEZ blocks were checked (`--l1-max 12`). Each is inscribed byte for byte in channel `04…04` of the Logos Blockchain. |

Against run-021's live record (its jobs refresh it every 2 hours, so it is newer than the committed one) and the
bridge record, the same command also gave 13 PASS, 0 FAIL, 3 PENDING at 13:45Z. Its finality check found 80 of 100
recorded transaction mentions in Finalized blocks. The rest were 10 of run-021's newest daemon transactions (blocks
22,649 to 22,929), not yet Finalized.

**Leak scan**, run at 14:06Z over the three records with `--keys` for run-021's keys
(`ferrata-day1 secrets-check`): **CLEAN**.

- It kept 69 LEZ transactions of the run's accounts and programs (blocks 22,130 to 23,034), 17 Sepolia transactions
  and 22 vault logs.
- The claim side has 6 transactions: 2 claims, 2 gas drops and 2 credit receipts. The burn side has 3: 2 burns and
  the gas funding of the public burn.
- It compared 24 deposit/claim pairs and found 0 links. There are no releases yet, so no burn/release pairs.
- None of run-021's 10 keys is in the 155 public files.
- Run-022's keys were checked by its own `record.sh` (`e2e/runs/testnet041-bridge-1/scrub.txt`).

**Attack probes** on the public testnet (`e2e/runs/testnet041-probes-1/`), paid by run-021's payer, 748,648 LEZ
units in all:

| probe | transaction | block | refusal | fee charged |
|---|---|---|---|---|
| `attest-wrong-slot` | `6b49e663…83e2` | 23,029 | exit code 213 `NO_RECORD` | 285,464 |
| `attest-wrong-block` | `4c38dd67…d690` | 23,031 | exit code 120 `HeaderHashMismatch` | 463,184 |

- **Replayed claim:** the `ferrata` CLI refused it before sending, with `ALREADY_CLAIMED` (250). This is run-022's
  step I11.
- **Burn beyond holdings** and **the RFP-021 central adversarial test on the public instance:** not sent. The
  probes record says why. Both are refused in the executor rehearsal (34 of 34 attacks refused).
