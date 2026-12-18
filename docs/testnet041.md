# Ferrata on the public LEZ testnet (v0.4.1): re-check the run yourself

The run's records are `e2e/runs/testnet041-1/` (the attestation instance, run-021) and
`e2e/runs/testnet041-bridge-1/` (the bridge, run-022). One command re-checks both from public endpoints only. It
needs no key and sends no transaction:

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    --expect-delta 39660 --binaries DIR      # DIR: ferrata_lez.bin, ferrata_bridge.bin (optional, see below)
```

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
python3 -I scripts/leakscan-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-1 \
    [--keys KEYS_DIR --day1 ferrata-day1]...
```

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
`FERRATA_TESTNET_SEND=yes` and `PROBES_ACCEPT_COST=yes`. The return leg's probes (rule A, Sepolia, `eth_call` only)
are `out/rulea/bin/probes-public.sh`.
