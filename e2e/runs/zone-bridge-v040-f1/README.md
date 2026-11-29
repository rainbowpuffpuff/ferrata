# zone-bridge-v040-f1: the v0.4.0 round trip's checkpoint proven again with the post-F-1 checkpoint_b_lez040

Internal review 2026-11-27 F-1 ([ADR 0063](../../../docs/decisions/0063-v040-checkpoint-proofs-name-their-fee-recipient.md)):
LEZ v0.4.0's checkpoint programs now read a 20-byte checkpoint-fee recipient (`prover`) after the rule's input and
commit it as journal word 17. This record is a real proof of the new rule (B) program over the round trip's own
checkpoint ([`../zone-bridge-v040/`](../zone-bridge-v040/README.md): four LEZ v0.4.0 sequencers on a Logos Blockchain
0.4.0-rc.2 node, blocks 26..=114, three of four attestations, n = 4, t = 3), and the fixture the vault's real-verifier
tests take from it. Nothing was sent to any network.

**Inputs.**
- The program: `checkpoint_b_lez040` after F-1, `0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b`,
  binary sha256 `2f388bde…777c`, built at `e2bf4168`
  ([`docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/`](../../../docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/)).
- The input: the round trip's recorded input `../zone-bridge-v040/checkpoint/zone-25-114.input` (811,296 bytes, sha256
  `043586ba…d2a8`) followed by the prover `0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC` (the third development account of
  Foundry's public test mnemonic, so a local rehearsal can claim its fees): 811,316 bytes, sha256 `5a15b3a1…9263`. It is
  not committed again: `checkpoint_core::lez_0_4_0::prover::append` of those two (what `realblocks-crown --prover` of the
  v0.4.0 build writes) gives it, and [`checkpoint/zone-25-114-f1.json`](checkpoint/zone-25-114-f1.json) records both
  sha256s.
- The expected journal: the round trip's recorded 17-word journal (sha256 `406a84c8…d812`) followed by the prover's word
  (12 zero bytes, the 20 bytes): 576 bytes, sha256 `88bd8ea9…1234` (`zone-25-114-f1.json`; checkpoint-core's
  `tests/lez_0_4_0_prover.rs` derives the same from the recorded input with the native rule).

**Run** (29 November 2026, a desktop, Intel Core Ultra 7 265KF, 20 threads, 16 used, `nice -n 10`; RISC Zero 3.1.0,
`ferrata-e2e` of `bridge/e2e` and the Groth16 wrapper `e2e/crown/wrap.py` as committed in
`9aff85af43f53d3bf7cf28d25104ed7e2a2c5b66` (the commit that adds this record; its parent
`70b9e5eb95d0940bc4c0584103ee5e22801b449a` has the same `bridge/e2e`, `e2e/crown` and `vault/test/ProverBinding.t.sol`
trees, byte for byte; whether the run's worktree held other uncommitted changes is not recorded), `RISC0_DEV_MODE`
unset). `receipt_sha256` in `checkpoint/receipts/groth16.json` was added afterwards, from the committed
`receipt-groth16.bin` (1,649 bytes), so that both receipts are pinned by their metadata:

| Step | Result | Record |
|---|---|---|
| `ferrata-e2e exec` (r0vm's executor) | the guest's journal equals the expected one, 576 bytes; 21,530,741 user cycles, 23 segments of 2^20 | [`checkpoint/exec.json`](checkpoint/exec.json) |
| `ferrata-e2e prove` (CPU, succinct) | 1,436.1 s, 00:43:57-01:07:53 UTC; receipt 224,378 bytes, verifies under the image id; journal equal | [`checkpoint/prove.json`](checkpoint/prove.json), [`checkpoint/receipts/receipt-succinct.bin`](checkpoint/receipts/receipt-succinct.bin) |
| `ferrata-e2e p254` (identity_p254) | 19.7 s, seal 222,668 bytes | [`checkpoint/p254.json`](checkpoint/p254.json) |
| Groth16 step: RISC Zero 3.1's prover image (`risczero/risc0-groth16-prover:v2026-10-20.1`, by digest) on the build box (`e2e/crown/wrap.py`) | exit 0, 13 s | - |
| `ferrata-e2e groth16`, then `verify` | Groth16 receipt 1,649 bytes, seal 260 bytes, selector `0xe71e6620` (verifier 3.1.0); verifies, journal equal | [`checkpoint/receipts/`](checkpoint/receipts/) (`groth16.json`, `seal.hex`, `journal.hex`) |

The earlier proof of the same input without the prover took 1,700.8 s on the build box (32 threads) with the pre-F-1
program; the executor's cycle count here is 69 lower (21,530,810 there).

**The fixture:** [`vault/test/real/fixtures/zone-bridge-v040-f1.json`](../../../vault/test/real/fixtures/zone-bridge-v040-f1.json),
`zone-bridge-v040.json` with `imageId`, `journal`, `journalSha256`, `seal` from `checkpoint/receipts/` and `prover` added
(the releases, keys, tips and deposits unchanged: the release statements and their seals name the same vault address and
configuration):

```sh
R=e2e/runs/zone-bridge-v040-f1
jq --arg j "0x$(tr -d '\n' < $R/checkpoint/receipts/journal.hex | sed 's/^0x//')" \
   --arg s "0x$(tr -d '\n' < $R/checkpoint/receipts/seal.hex | sed 's/^0x//')" \
   --arg img "$(jq -r .image_id $R/checkpoint/receipts/groth16.json)" \
   --arg js "0x$(jq -r .journal_sha256 $R/checkpoint/receipts/groth16.json)" \
   --arg p "$(jq -r .prover $R/checkpoint/zone-25-114-f1.json)" \
   '. + {_source: "...", imageId: $img, journal: $j, journalSha256: $js, seal: $s, prover: $p}' \
   vault/test/real/fixtures/zone-bridge-v040.json > vault/test/real/fixtures/zone-bridge-v040-f1.json
```

**Check it:**
- `cd vault && forge test --match-path test/real/ZoneBridgeV040F1.t.sol` (RISC Zero's Groth16 verifier 3.1.0 and its
  emergency stop in Foundry's EVM, `FerrataVaultV040` at the address and chain id the journal names): the journal is the
  round trip's and the prover's word; accepted with its prover, sent by a relayer (381,891 gas); final after the wait; both
  releases paid, each crediting the checkpoint fee to the prover, who claims it; refused under another prover, the zero
  prover and the two-argument submission; a watcher that cancels and sends the same calldata again leaves the fees with
  the prover; a v5 vault refuses this seal and a `FerrataVaultV040` pinning the pre-F-1 program refuses the round trip's
  own seal; the template pins this program.
- `python3 -I scripts/verify.py seals-v3.1` verifies this seal offline against the image id and `journal.hex` (pure
  Python, RISC Zero 3.1.0's verifying key); `python3 -I scripts/verify.py lez040-checkpoint-pins` holds the fixture to
  this record and to the image-id record.

**The exploit before and after** ([`red/`](red/)): [`red/F1Exploit.t.sol`](red/F1Exploit.t.sol) is the watcher's
cancel-and-resubmit on the vault the v0.4.0 path deployed at `d86b4eb0` (FerrataVault v5, the pre-F-1 program): copied
into `vault/test/` of a clean worktree of `d86b4eb0`, `forge test --match-path test/F1Exploit.t.sol` fails, the prover
credited 0 and the watcher the 0.005 ETH fee ([`red/red.log`](red/red.log)). At the same Ferrata tree
`9aff85af43f53d3bf7cf28d25104ed7e2a2c5b66`, the same steps and assertions with the submission naming the prover,
`vault/test/ProverBinding.t.sol` `test_F1_aWatcherWhoCancelsAndResubmitsIsNotPaid`, pass on `FerrataVaultV040`
([`red/green.log`](red/green.log)). The v5 vault is unchanged at that commit, so `red/F1Exploit.t.sol` still fails there
(F-1 is open on rc3:
`test_F1_stillOpenOnTheV5Vault`).
