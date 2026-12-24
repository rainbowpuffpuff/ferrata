# Your own crossing on Logos's public testnet

This guide is for a reviewer who wants to move test funds across themselves. You deposit on Sepolia, claim on
LEZ's public testnet (`https://testnet.lez.logos.co`, LEZ v0.4.1), then burn back. The guide ends with what happens
after the burn: a checkpoint, rule (A)'s wait and the release on Sepolia.

Every command below is one our runs used:
- run 022, 18 to 19 December 2026 ([`e2e/runs/testnet041-bridge-1`](../../e2e/runs/testnet041-bridge-1/transactions.tsv));
- the return leg, 19 to 20 December ([`e2e/runs/testnet041-return-1`](../../e2e/runs/testnet041-return-1/README.md));
- 18 more crossings on 22 December 2026.

The times are from those runs, on our PC. [The last section](#what-was-run-for-this-guide) lists the commands run
again for this guide (every one that sends nothing) and those that were not.

To watch the deployment without sending anything, run this from the repository:

```sh
python3 -I scripts/live-testnet041.py      # serves a page on 127.0.0.1 and prints its address; --text prints the facts once
```

It reads both chains live: the light client, the deposits, claims, burns and releases, and the return leg
([`scripts/live-testnet041.py`](../../scripts/live-testnet041.py)). Your crossing shows there as one more deposit,
claim and burn. The page is of the first vault, the one this guide uses; `--vault 2` shows the second one, with RISC
Zero's verifier 3.2.0. [`docs/testnet041.md`](../testnet041.md) re-checks the recorded runs.

![The live view of the public testnet run, 390 pixels wide](live-testnet041.png)

## Time and cost

| Leg | Time in our runs | Cost to you (test funds) |
|---|---|---|
| Set-up, once | LEZ's sources: 12 s. The `ferrata` build: 4 min with a warm build cache (not timed from scratch) | nothing |
| Ethereum to LEZ: deposit, import, claim | 3 h 10 min on 22 December: deposits 11:08 to 11:11Z, import 14:14Z, first claim applied 14:18Z. Those claims went at once (`--no-delay`); the default claim delay adds 1 to 12 h | 0.001002 ETH and about 0.00000013 ETH of gas; about 6.4 million LEZ units |
| The burn on LEZ | 7 to 18 min (a private burn, proven on our CPU) | about 6.0 million LEZ units |
| LEZ to Ethereum: checkpoint, wait, release | 13 h 20 min from the candidate to the releases (19 to 20 December). 11 h 31 min of it is rule (A)'s wait | 0.71 to 0.92 million gas to send the release yourself, or no gas through a relayer |
| **Round trip** | **About 18 h if each step starts as soon as it can.** Today the checkpoint starts when we start it | **You get back 0.000999 ETH (0.000997 ETH through a relayer). About 12.4 million LEZ units of fees, and about 5.2 million more to move native LEZ to your private account** |

LEZ fees are paid in native LEZ units. There is no faucet: see [step 4](#4-native-lez-for-the-fees).

## What needs us today

| Step | Who may do it | Who does it today |
|---|---|---|
| Light-client updates on LEZ (Sepolia's finalized headers) | Anyone: the program checks the sync committee's signatures itself ([the attestation design](../design/attestation.md), §1) | We do, every 2 h |
| `ImportRoot`: the vault's deposit root, onto LEZ | Anyone ([`lez/BRIDGE.md`](../../lez/BRIDGE.md), message 1) | We do, with `ferrata-day1 --stage bridge-import` ([RUN-ORDER](../../deploy/testnet041/RUN-ORDER.md), I6). The `ferrata` tool has no command for it |
| Native LEZ for your fees | A Channel Deposit from the Logos Blockchain testnet ([`lez/testnet04/NOTES.md`](../../lez/testnet04/NOTES.md), §2). We did not try it for this guide | We, by hand (see below) |
| The checkpoint: candidate, beacon, Echo, finalisation | Anyone may send each call. `recordBeacon` and `submitCandidate` are permissionless and `finalize` checks no sender ([`vault/src/FerrataVault.sol`](../../vault/src/FerrataVault.sol)); the Echo is a no-op anyone may send | We do. Its two proofs need our return lane's driver, a Logos Blockchain node and about 1 h of CPU each. There is no schedule |
| The release on Sepolia | Anyone (`release` is permissionless) | You, or a relayer. The public testnet publishes no relayer; ours takes jobs from a folder on our PC |

The light client's updates run by themselves. Beyond them, today you need us three times: native LEZ before your
claim, an import after your deposit, and a checkpoint after your burn. Ask in an issue in this repository. We do
each of the three by hand, so an answer can take a day or more. This is a test, not a service: we may be unable to help.

## Before you start

You need:
- **A Linux x86-64 PC.** For private proofs, the declared minimum is 16 GB of memory and 8 cores with 16 threads
  ([traceability](../traceability.md), P.4). A private proof on CPU peaked at 9.18 GiB
  ([`lez/RESULTS.md`](../../lez/RESULTS.md)).
- **About 0.0011 Sepolia ETH** at an address whose keystore you hold (Foundry's `cast wallet import` makes one).
  We did not test a Sepolia faucet for this guide.
- **Tools:** git; Rust 1.98.1 ([`cli/rust-toolchain.toml`](../../cli/rust-toolchain.toml)); the system packages
  `libpcsclite-dev` and `protobuf-compiler` (the ones CI installs); Foundry's `cast`.
- **RISC Zero's `r0vm` 3.1.0**, LEZ v0.4.1's version: `rzup install r0vm 3.1.0`
  ([`scripts/ci/install-risc0.sh`](../../scripts/ci/install-risc0.sh) installs the rest of RISC Zero's tools).
  Read [our note on RISC Zero's advisory of 15 December 2026](../security/risc0-advisory-2026-12-15/README.md)
  first: it reports forged receipts in RISC Zero 3.1.0 and earlier.

Build the tools. `cli/v040/build.sh` rewrites manifests, so it runs on a copy of the tree:

```sh
scripts/fetch-upstream.sh            # LEZ's sources, read-only clones at ../upstream (12 s here: 6 trees, 208 MB)
mkdir ../ferrata-src && git archive HEAD | tar -x -C ../ferrata-src
LEZ_TAG=v0.4.1 cli/v040/build.sh ../ferrata-src build --features seqnet --bin seqnet-fund
export PATH="$PWD/../ferrata-src/cli/target/release:$PATH"     # ferrata, seqnet-fund
```

The bridge program's binary, `ferrata_bridge.bin`, is rebuilt from source. The build needs RISC Zero's guest Rust
1.91.1 (`scripts/ci/install-risc0.sh`). Then check its sha256 against
[`lez/results/v0.4.1/ids-v0.4.1.tsv`](../../lez/results/v0.4.1/ids-v0.4.1.tsv):

```sh
lez/scripts/guest-ids.sh --tag v0.4.1 --out ../guests
sha256sum ../guests/bin/ferrata_bridge.bin   # 7d07e586dbd5c968c94790e3809533b10e4a486da7068554d133043d80b2c031, 646,252 bytes
```

## 1. Settings and a seed

The settings of every `ferrata` command ([RUN-ORDER](../../deploy/testnet041/RUN-ORDER.md), "Settings"):

```sh
export FERRATA_ETH_RPC=https://rpc.sepolia.ethpandaops.io FERRATA_CHAIN_ID=11155111 \
  FERRATA_VAULT=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 FERRATA_FROM_BLOCK=12365517 \
  FERRATA_SEQUENCER=https://testnet.lez.logos.co \
  FERRATA_BRIDGE_ACCOUNT=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531 \
  FERRATA_BRIDGE_PROGRAM=../guests/bin/ferrata_bridge.bin \
  FERRATA_ZONE_ID=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb \
  FERRATA_SEED=keys/seed.txt FERRATA_LEZ_WALLET=keys/lez-wallet FERRATA_LEZ_PASSWORD_FILE=keys/lez.pass \
  FERRATA_RPC_PACE_MS=1000
ferrata lez-version
ferrata status --token 0x0000000000000000000000000000000000000000 --token 0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F
```

- Sepolia's RPC: on 22 December, `https://ethereum-sepolia-rpc.publicnode.com` refused the vault's older logs
  (error 4444, "pruned history unavailable"). ethpandaops served them, but it answers bursts with HTTP 429: wait,
  then run the command again.
- `FERRATA_RPC_PACE_MS=1000` waits a second before each call of the wallet's sync and of the zone's history read,
  on the shared LEZ endpoint.
- `lez-version` answered in 0.4 s: `match: this ferrata may sign and send there`.
- `status` took 2 min 46 s. It reads the vault, then the zone's whole history one paced call at a time: on
  22 December at 17:49Z, 135 LEZ calls (124 block ranges, 20 of them over the endpoint's 10 MiB cap and asked again
  smaller), 20 deposits, nothing frozen, the release delay 120 s, 47 light-client jobs applied, the newest imported
  root `root(cid, 20)`, 20 burns published.

Make a seed, as [`deploy/testnet041/gasdrop.sh`](../../deploy/testnet041/gasdrop.sh) makes its relayer's. Keep
`keys/` to yourself, at mode 700: the seed controls everything below, and LEZ's wallet makes its own folder inside
with your usual file modes (755 and 644 here).

```sh
( umask 077; mkdir -p keys
  cast wallet new-mnemonic --words 12 | awk 'f == 0 && /^Phrase:/ {getline; print; f = 1}' > keys/seed.txt
  head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > keys/lez.pass )
ferrata keys --accounts 1
```

`keys` prints your LEZ public account `/0` with its initial key, and your private account `/0`. It prints no
secret unless you add `--show-secrets`. Our test seed's:

```text
LEZ public accounts (wallet key tree, /a):
  /0  0x2716fddec0c00e1224e1af437aa257bbd17f3e9bc501b22af7a4e8539a2dc89f  initial key 0058cf9cda0f0b12…ffbb7947f
LEZ private accounts (wallet key tree, /a):
  /0  0x933a2c45b3c8f2a4774aaa63196e9184ef525e757e6088f9fbcb0fbf08811a96
```

## 2. Deposit on Sepolia

You need 0.001002 ETH and gas: the 0.001 ETH denomination and its 0.000002 ETH relay fee. The deposit's gas
estimate was 220,249 gas, about 0.00000013 ETH at 22 December's price.

```sh
ferrata deposit --denomination 0 --from 0xYourAddress     # a dry run: what would be sent, and its cost
ferrata deposit --denomination 0 --keystore <keystore> --password-file <file> --send --yes
```

Or deposit 100 TUSD, the test token, which mints to anyone (6 decimals; you need 100.25 TUSD with the relay fee):

```sh
cast send --keystore <keystore> --password-file <file> --rpc-url $FERRATA_ETH_RPC \
  0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F 'mint(address,uint256)' 0xYourAddress 1000000000
ferrata deposit --token 0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F --denomination 0 --approve \
  --keystore <keystore> --password-file <file> --send --yes
```

The ETH dry run printed, on 22 December at 15:37Z (shortened where marked `…`):

```text
deposit to the vault 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 on chain 11155111
  denomination  0.001 ETH (1000000000000000 base units, 18 decimals)
  mint fee      0 ETH (0 base units, 18 decimals)  (schedule 0)
  relay fee     0.000002 ETH (2000000000000 base units, 18 decimals)  (paid to the relayer that submits your claim)
  total         0.001002 ETH (1002000000000000 base units, 18 decimals)
  …
  destination   your private LEZ account /0 (hidden: C commits to it)
  …
  claim delay   7 h after the deposit (from your seed; `ferrata claim` waits for it)
…
cost: 0.001002 ETH (…) to the vault, and a network fee of about 0.000000130929000291 ETH (…) (220249 gas at 594459 wei, eth_estimateGas)
…
not sent: a dry run (add --send --yes to sign and send)
```

Sent, it waits for the receipt and ends with `sent: 0x… in block N`.

## 3. Wait for the import

Three things happen before you can claim:
1. Sepolia finalizes your deposit's block: 13 to 19 min.
2. The light client records a finalized Sepolia header at or after that block. Our updater sends one every 2 h.
3. Someone sends `ImportRoot` under that record. Today we do. On 22 December it took 169 s to send, and we paid its
   fee: 3,568,392 LEZ units.

On 22 December, the deposits went in at 11:08 to 11:11Z. The import covering them was applied at 14:14Z, in LEZ
block 26,549: 3 h 3 min to 3 h 6 min later.

`ferrata scan` shows each deposit of your seed as not yet imported, claimable under `root(n)`, claimed or refunded.
It took 12 s here. The live view's bridge section shows the imported count.

## 4. Native LEZ for the fees

A private claim pays its LEZ fee inside its proof, from your private account `/0`. That account starts empty, and
there is no faucet ([`lez/testnet04/NOTES.md`](../../lez/testnet04/NOTES.md), §2). There are two ways to fund it.

**From us, today's way.** Open an issue with your public `/0` and its initial key (`ferrata keys` prints both; neither
is secret). The issue links your GitHub account to that LEZ account. We then send native LEZ to it, as we funded
run 022's recipient (RUN-ORDER B2: `ferrata-day1 transfer … --to <its /0> --to-pk <its initial key> --amount …`).
Ask for 40,000,000 LEZ units. Then move 25,000,000 of them to your private `/0`:

```sh
seqnet-fund --private-only --sequencer https://testnet.lez.logos.co --seed keys/seed.txt \
  --lez-wallet keys/lez-wallet --lez-password-file keys/lez.pass --private-amount 25000000
seqnet-fund --balances --sequencer https://testnet.lez.logos.co --seed keys/seed.txt \
  --lez-wallet keys/lez-wallet --lez-password-file keys/lez.pass    # sends nothing: both balances
```

- On 22 December this move's proof took 442 s on our CPU. It was seen on the zone 89 s later.
- Its fee, 5,181,288 LEZ units, came from the public `/0`.
- The move links your public `/0` to your private `/0` for the amount moved.

**A Channel Deposit** from the Logos Blockchain testnet is LEZ's own way in. You lock Logos Blockchain notes into the
zone's channel, with your account's deposit code as metadata (NOTES §2). We did not try it for this guide.

How much you need:
- A private claim's fee was 6.36 to 6.40 million LEZ units. The wallet sets aside about 10.4 million for it and gets
  the rest back (the receipt's refund).
- A private burn's fee was 6.02 million, with about 9.8 million set aside.
- So 25,000,000 in your private `/0` covers both.

The relayer's gas drop (on by default) would pay the claim's fee instead, without that link. But the public testnet
publishes no gas-drop relayer: its `/relayer/gas-drop` answers HTTP 405 (RUN-ORDER, §G). Ours takes jobs from a
folder on our PC. So you claim with `--no-gas-drop`.

## 5. Claim on LEZ

You need the bridge program's binary, native LEZ in your private `/0` (step 4), and about 10 GiB of free memory.

```sh
ferrata claim --no-gas-drop                                   # a dry run
ferrata claim --no-gas-drop --send --yes                      # refused until your claim delay ends
ferrata claim --no-delay --no-gas-drop --leaf N --send --yes  # at once, as our runs did
```

- **The claim delay.** Without `--no-delay`, the tool holds a claim until a delay drawn from your seed ends, 1 to
  12 h after the deposit. `--no-delay` claims at once: anyone can then link the claim to its deposit by time. Our
  runs accepted that (RUN-ORDER, the owner's decisions).
- **Time.** On 22 December the claims' proofs took 212 to 436 s with our GPU. We have no CPU timing of a claim from
  that day; the burns' proofs, of the same kind, took 7 to 14 min on our CPU. A claim was applied 44 to 355 s after
  it was sent.
- **The wallet's first sync.** A new wallet first reads the zone's blocks. On 22 December that took 18 min for
  26,623 blocks (295 calls); in run 022, about 7 min for 22,300 blocks.
- **Fee.** 6,360,576 to 6,397,184 LEZ units on 22 December.

What the claim printed on 22 December at 14:14Z (shortened where marked `…`). It was applied in LEZ block 26,554
at 14:18:35Z:

```text
claim on LEZ (configuration 0x1df9bec0cae60359bc4d1e6f293a5704d1ccfc6856c0a92271597aa0650585c5):
  deposit      100 TUSD (100000000 base units, 6 decimals) to your private account /0, under root(cid, 20)
  would send   ClaimPrivately, proven locally by LEZ's wallet (the witness stays in the proof) to the bridge program 0x2de1cc05…f531
  …
  anonymity    10 deposits of 100 TUSD (100000000 base units, 6 decimals) under root(cid, 20), less those claimed in plaintext: on chain this claim could be any one of them
  relay fee    0.25 TUSD (250000 base units, 6 decimals) minted here (paid with the deposit on Ethereum); the LEZ fee is paid inside the proof, by the private account that proves
…
sent: ea5e6b95fe873cc55267c6ace9f7ee56212f93fd699039c755d0de399f582272
```

## 6. Burn back

```sh
ferrata burn --amount 0.001 --recipient 0xFreshAddress                          # a dry run
ferrata burn --amount 0.001 --recipient 0xFreshAddress --send --yes
# TUSD: --token 0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F --amount 100
```

- Use a fresh recipient address. The tool warns when the recipient is a depositor of the vault.
- **Time.** On 22 December the private burns' proofs took 439 to 837 s on our CPU. They were applied 2 to 230 s
  after they were sent.
- **Fee.** 6,021,336 to 6,022,448 LEZ units.

What a burn printed on 22 December at 12:24Z (shortened where marked `…`):

```text
burn on LEZ (configuration 0x1df9bec0cae60359bc4d1e6f293a5704d1ccfc6856c0a92271597aa0650585c5):
  amount       0.001 ETH (1000000000000000 base units, 18 decimals) from your private account /0
  recipient    0x207481Fbf099EA0aF06043e3Ef0ffBfA49935655 on Ethereum (bound into COut, encrypted in the memo)
  …
  cost         at release, the burn fee 0 ETH (0 base units, 18 decimals) and the checkpoint fee 0.000001 ETH (1000000000000 base units, 18 decimals) in force now are deducted: the recipient receives 0.000997 ETH (…)
…
sent: 6f91424177f327fa8f73709387b4dea502cdd8f49c9dc1725987e5996a938c56
burn counter 4 stays reserved in …/ferrata-burns.json until the burn is on the zone
```

A public burn is quicker but shows your public account on LEZ:
`ferrata burn --from public --i-accept-public-account --amount 0.001 --recipient 0x… --payer <your public /0> --send --yes`.
On 22 December one took 19 s to send and was applied 168 s later. Its fee was 1,295,632 LEZ units, paid from the
public `/0`.

## 7. The way back: a checkpoint and rule (A)'s wait

Sepolia releases a burn only against the burn root of a finalised checkpoint. Under rule (A) a checkpoint takes two
proofs over LEZ's blocks. In the return run of 19 to 20 December:

1. **The candidate.** Built and proven on our PC's CPU: 55 min for 619 LEZ blocks (53 min 41 s of STARK proving,
   then 61 s to wrap it for Sepolia). `submitCandidate` was mined at 2026-12-19 14:29:24Z. Its wait W started then: 39,660 s + 2 × 900 s = 41,460 s, that is 11 h 31 min.
2. **After W.** A beacon on Sepolia (`recordBeacon`, 02:00:48Z), its nonce in an `Echo` on LEZ (02:03:46Z), then the
   finalisation's proof (58 min for 1,782 blocks) and `finalize` (03:46:24Z).
3. **The release delay.** 120 s after the finalisation.

The two releases were mined at 03:49:24Z and 03:49:36Z: 13 h 20 min after the candidate.

Today we build checkpoints by hand. Say in your issue when your burn is applied. The live view's return-leg section
shows a candidate and when its wait ends.

## 8. Release on Sepolia

Once a finalised checkpoint covers your burn and its release delay has passed, either way works:

```sh
ferrata release --program release.bin --prove --job-out job.json      # a relayer wraps the proof and sends it
ferrata release --self-send --seal seal.hex --keystore <keystore> --password-file <file> --send --yes
```

- `release.bin` is the release guest's binary. Its image id is in the return run's record
  ([`e2e/runs/testnet041-return-1`](../../e2e/runs/testnet041-return-1/README.md)).
- `--self-send` needs a Groth16 seal. The return run wrapped its release proofs with RISC Zero's pinned Groth16
  prover image, under podman. Its two releases used 923,302 and 707,450 gas.
- Self-sent, the recipient receives 0.000999 ETH; through a relayer, 0.000997 ETH (the relayer keeps 0.000002 ETH).
- [`cli/README.md`](../../cli/README.md) describes every option.

## What was run for this guide

On 22 December 2026, between 15:31 and 16:03Z, on our PC, with this branch's tree before `ferrata`'s history read was
paced. `status`, `scan` and `claim` read that history; they now wait `FERRATA_RPC_PACE_MS` before each call (step 1).
Raw outputs are kept with the report of this work, not in the repository.

**Run** (these send nothing):

| Command | Result |
|---|---|
| `scripts/fetch-upstream.sh`, on a fresh `git archive` copy | exit 0 in 12 s: 6 trees, 208 MB |
| `LEZ_TAG=v0.4.1 cli/v040/build.sh SRC build` | exit 0 in 239 s, on 3 cores, with a warm build cache |
| the same with `--features seqnet --bin seqnet-fund` | exit 0 |
| `lez/scripts/guest-ids.sh --tag v0.4.1 --out ../guests --dry-run` | exit 0: it prints the cargo command and builds nothing |
| the seed (`cast wallet new-mnemonic`), then `ferrata keys --accounts 1` | a throwaway test seed; its public ids are above |
| `ferrata --help`, `ferrata lez-version` | `match: this ferrata may sign and send there` |
| `ferrata status --token … --token …` | exit 0 in 13 s. Paced, at 17:49Z: exit 0 in 166 s, the figures in step 1 |
| `ferrata deposit --denomination 0 --from …`, for ETH and for TUSD | exit 0; the ETH output is in step 2. TUSD's shows the allowance needed: 100.25 TUSD |
| `ferrata scan` | exit 0 in 12 s: `deposits of this seed: 0` |
| `ferrata claim --no-delay --no-gas-drop`, a dry run | exit 1 in 12 s: `error: nothing to claim` (the test seed has no deposit) |
| `ferrata burn --amount 0.001 --recipient …`, a dry run | exit 1 after 18 min (the new wallet's first sync): `error: refused: LEZ bridge program exit code 254 INSUFFICIENT_BALANCE (checked before sending: the holding is 0 base units)` |
| `seqnet-fund --balances …` | exit 0 in 6.5 s: both balances 0 |
| `python3 -I scripts/live-testnet041.py --text` | exit 0: every value read agrees |

**Not run** (each sends, or needs funds the test seed does not have):
- `ferrata deposit … --send --yes`, and the TUSD `mint` and `approve`.
- `ferrata-day1 … --stage bridge-import` (`ImportRoot`), and the light client's updates.
- The native LEZ transfer to a public `/0`, and `seqnet-fund --private-only`.
- `ferrata claim … --send --yes` and `ferrata burn … --send --yes`.
- The checkpoint: its two proofs, `submitCandidate`, `recordBeacon`, the `Echo` and `finalize`.
- `ferrata release`, in any form: the test seed has no burn.
- `rzup install r0vm 3.1.0` and `scripts/ci/install-risc0.sh`: both were already installed on our PC.
- `lez/scripts/guest-ids.sh` without `--dry-run`. We used our build's `ferrata_bridge.bin`; its sha256 is the one
  above.
- A Sepolia faucet, and a Channel Deposit from the Logos Blockchain testnet.

The LEZ explorer at `explorer.testnet.lez.logos.co` showed none of our blocks or transactions on 22 December.
Check yours with the live view, with `ferrata recover`, or with the RPC's `getTransactionReceipt`.
