# zone-v040-rule-a-f1: rule (A) on LEZ v0.4.0 proven for real with the post-F-1 checkpoint_lez040

A real RISC Zero 3.1.0 proof of LEZ v0.4.0's rule (A) checkpoint program after internal review F-1
([ADR 0063](../../../docs/decisions/0063-v040-checkpoint-proofs-name-their-fee-recipient.md): the program reads a 20-byte
checkpoint-fee recipient, `prover`, after the rule's input and commits it as journal word 17), over the recorded four-key
v0.4.0 zone [`../zone-v040-four-keys-1/`](../zone-v040-four-keys-1/) (four LEZ v0.4.0 sequencers on a Logos Blockchain
0.4.0-rc.2 node), wrapped to Groth16, and the fixture the vault's real-verifier suite takes from it. Rule (B)'s post-F-1
proof is [`../zone-bridge-v040-f1/`](../zone-bridge-v040-f1/README.md). Nothing was sent to any network.

**What is proven.** Rule (A) over the zone's real blocks 1..=71: T = block 24 with its producer's real inscription, and
the first real support inscription after T by each of the zone's three other keys (blocks 25, 48 and 71), all four keys
the zone's own (no stand-ins), from the zone's state before block 1. The journal: n = 4, t = 3, floors 3 and 2, tip 24,
no burn, echo nonce zero, word 17 the prover. That makes it a rule (A) **candidate**: finalising it needs a second rule
(A) proof over the same checkpoint whose journal echoes a beacon recorded after the candidate's wait, and that proof was
not made. The zone ran no bridge program, so there is no burn and no release.

**Inputs.**
- The program: `checkpoint_lez040` after F-1, `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`,
  binary sha256 `0fbc547f…d23c` (452,780 bytes), as pinned by
  [`docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/`](../../../docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/).
  It was built for this run at `e4c8da29` (the commit the logs name: this branch's first commit before its history
  was rewritten after review; its tree, `3cbbc78b…`, is `d58f501f`'s, and its `bridge/`, `e2e/crown/` and `checkpoint/`
  but one test file are the base `9652f97c`'s), and the build was refused unless its ids matched the record. All three v0.4.0 checkpoint guests matched by image id, binary sha256 and size
  ([`logs/idcheck.log`](logs/idcheck.log), [`logs/ids-in-clone.tsv`](logs/ids-in-clone.tsv)).
- The input: [`vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.input`](../../../vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.input),
  62,889 bytes, sha256 `eebee809…fcdc3`. It is the rule (A) input (sha256 `eac777ec…1d01`) followed by the prover
  `0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC`, the third development account of Foundry's public test mnemonic, the
  same as rule (B)'s post-F-1 proof. checkpoint-core's ignored writer `write_the_v040_rule_a_f1_fixture`
  (`tests/lez_0_4_0.rs`) writes it from the committed zone record, and
  `the_v040_rule_a_f1_fixture_is_this_checkpoint` holds the committed copy to that output. On the desktop, before
  proving, the writer gave both files byte for byte again ([`logs/coretests.log`](logs/coretests.log): `WRITER-EQUAL`,
  after checkpoint-core's v0.4.0 tests, 66 passed).
- The expected journal: the meta [`cp-lez040-a-f1.json`](../../../vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.json)'s
  576 bytes, sha256 `bb83c5e9…5244`. The native rule gives that journal; its first 17 words, before F-1's word, have
  sha256 `fd94ab72…3b9f`.

**Run** (29 November 2026, a 20-core desktop, 12 threads (`RAYON_NUM_THREADS=12`), `nice -n 10`; RISC Zero 3.1.0
(`r0vm` 3.1.0), `ferrata-e2e` of `bridge/e2e` and the Groth16 wrapper `e2e/crown/wrap.py` at that commit;
`RISC0_DEV_MODE` unset). [`logs/steps.txt`](logs/steps.txt) has every desktop step's exit code, duration and UTC end time
(the Groth16 prover image's run is [`logs/groth16-prover.log`](logs/groth16-prover.log)). The logs' `desktop-run/` is
the run's working folder on the desktop; other paths are relative to the repository root.

| Step | Result | Record |
|---|---|---|
| guest build (`methods-lez-0-4-0`, 12 jobs) and the id check | 63 s; the three ids, binary sha256s and sizes equal the record's | [`logs/methods.log`](logs/methods.log), [`logs/idcheck.log`](logs/idcheck.log) |
| `ferrata-e2e image-id` | `0x250c31ce…f34f`, sha256 `0fbc547f…d23c`: the pinned program, so the run went on | [`logs/imageid.log`](logs/imageid.log) |
| `ferrata-e2e exec` (r0vm's executor) | the guest's journal equals the expected one, 576 bytes; 4,104,153 user cycles, 5 segments (four of 2^20, one of 2^19) | [`checkpoint/exec.json`](checkpoint/exec.json) |
| `ferrata-e2e prove` (CPU, succinct) | 338.2 s, 21:16:19-21:21:57 UTC; receipt 224,378 bytes, verifies under the image id; journal equal | [`checkpoint/prove.json`](checkpoint/prove.json), [`checkpoint/receipts/receipt-succinct.bin`](checkpoint/receipts/receipt-succinct.bin) |
| `ferrata-e2e verify` (succinct) | verifies, journal equal | [`logs/verify.log`](logs/verify.log) |
| `ferrata-e2e p254` (identity_p254) | 25.5 s, seal 222,668 bytes | [`checkpoint/p254.json`](checkpoint/p254.json) |
| Groth16 step: RISC Zero 3.1's prover image (`risczero/risc0-groth16-prover:v2026-10-20.1`, by digest) as a Modal function (`e2e/crown/wrap.py`) | exit 0, 13 s (86 CPU-s), 6,299,801 constraints | [`logs/groth16-prover.log`](logs/groth16-prover.log) |
| `ferrata-e2e groth16`, then `verify` | Groth16 receipt 1,649 bytes, seal 260 bytes, selector `0xe71e6620` (verifier 3.1.0); verifies, journal equal | [`checkpoint/receipts/`](checkpoint/receipts/) (`groth16.json`, `seal.hex`, `journal.hex`), [`logs/verify-groth16.log`](logs/verify-groth16.log) |

`receipt_sha256` in `checkpoint/receipts/groth16.json` was added afterwards from the committed `receipt-groth16.bin`
(sha256 `329c5175…8eb5`), as in rule (B)'s record, so that both receipts are pinned by their metadata. For scale, rule
(B)'s post-F-1 proof over 89 blocks (811,316 bytes, 21.5M cycles, 23 segments) took 1,436.1 s on 16 threads of the same
desktop.

The commands, from the repository root (`$RISC0_HOME_CHECKPOINT`: a RISC Zero home whose `settings.toml` defaults to
the checkpoint guests' Rust 1.88.0, as `scripts/verify-lez040-ids.sh` requires):

```sh
(cd checkpoint && RUSTC_WRAPPER="$PWD/../scripts/guest-rustc" RISC0_BUILD_LOCKED=1 RISC0_HOME="$RISC0_HOME_CHECKPOINT" \
   cargo build --release -p methods-lez-0-4-0 --locked)
python3 -I scripts/reproduce/guest_ids.py "$PWD" ids-in-clone.tsv   # compared with the record's ids.tsv
(cd bridge && cargo build --release --locked -p ferrata-e2e)
E=bridge/target/release/ferrata-e2e
P=checkpoint/target/riscv-guest/methods-lez-0-4-0/ferrata-checkpoint-lez040-guest/riscv32im-risc0-zkvm-elf/release/checkpoint_lez040.bin
I=vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.input
M=vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.json
A=0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f
$E image-id "$P"            # the run stops unless image_id is $A and sha256 is the record's 0fbc547f…d23c
$E exec --program "$P" --input "$I" --meta "$M"
RAYON_NUM_THREADS=12 nice -n 10 $E prove --program "$P" --input "$I" --meta "$M" --out-dir receipts
$E verify --receipt receipts/receipt-succinct.bin --image-id $A --meta "$M"
$E p254 --receipt receipts/receipt-succinct.bin --image-id $A --out-dir work
FERRATA_WRAP_PROFILE=<a Modal profile> python3 e2e/crown/wrap.py work/input.json work/proof.json
$E groth16 --receipt receipts/receipt-succinct.bin --image-id $A --proof work/proof.json --out-dir receipts
$E verify --receipt receipts/receipt-groth16.bin --image-id $A --meta "$M"
```

**The fixture:** [`vault/test/real/fixtures/zone-v040-rule-a-f1.json`](../../../vault/test/real/fixtures/zone-v040-rule-a-f1.json)
is the input's meta unchanged, plus `imageId` and `seal` from `checkpoint/receipts/` and a `_proof` note:

```sh
R=e2e/runs/zone-v040-rule-a-f1
jq --arg img "$(jq -r .image_id $R/checkpoint/receipts/groth16.json)" \
   --arg s "$(tr -d '\n' < $R/checkpoint/receipts/seal.hex)" \
   '. + {_proof: "...", imageId: $img, seal: $s}' \
   vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.json > vault/test/real/fixtures/zone-v040-rule-a-f1.json
```

**Check it:**
- `cd vault && forge test --match-path test/real/ZoneV040RuleAF1.t.sol` (17 cases; [`logs/forge-suite.log`](logs/forge-suite.log):
  17 passed on the desktop with Foundry 1.3.6, its header naming the `vault/` tree it ran). The suite uses RISC Zero's
  Groth16 verifier 3.1.0 and its emergency stop in Foundry's EVM, with `FerrataVaultV040` in mode (A) at the address and chain id
  the journal names, `turnSeconds` 60 (the zone's posting timeframe) and floors 3 and 2. It checks:
  - the 18-word journal: domain, chain, vault, configuration, the zone's genesis state over its four keys, n = 4,
    t = 3, tip 24, no burn, echo nonce zero, and word 17 the prover;
  - the seal verifies through the stop for this program and journal;
  - acceptance with `submitCandidate(c, prover, seal)` from a relayer (466,019 gas measured in the test). The candidate
    stores the journal's digest and names the prover, and mode (A) records a beacon;
  - refusals of another prover, the zero prover and the two-argument call; each of the 18 journal words with one bit
    changed (refused by the verifier); each checkpoint field changed alone (refused by the verifier or by the vault's
    own check first); a flipped bit in each proof word, a forged proof behind the right selector, rule (B)'s real
    post-F-1 seal, a 3.0.x selector and an empty seal; another chain; a tripped emergency stop; vaults pinning rule
    (B)'s program or rule (A)'s pre-F-1 program; a v5 vault (17-word journals); other floors or three keys; a vault at
    another address;
  - a watcher who cancels and resubmits leaves the prover named;
  - what this one proof cannot do: be finalised. A beacon before the wait W = delta + (t - 1) × 60 s is too early; after
    it the candidate's seal is not a proof echoing the beacon; rule (B)'s finalisation is the wrong mode;
  - the template pins this program as rule (A)'s.
- `python3 -I scripts/verify.py lez040-checkpoint-pins` holds the fixture, the input and meta (the meta's fields against
  the journal's words), this record's metadata, both receipts' sizes and sha256s, `journal.hex`, `seal.hex` and the
  suite's three program constants to each other and to the checkpoint records. `python3 -I scripts/verify.py seals-v3.1` verifies this seal offline against the image id and the
  journal (pure Python, RISC Zero 3.1.0's verifying key).
- `cargo test --manifest-path checkpoint/Cargo.toml --locked -p checkpoint-core --features lez-0-4-0 --test lez_0_4_0`:
  the committed input and meta are the writer's output, and the native post-F-1 rule reproduces the journal and refuses
  a changed block, another prover against the expected journal, and the zero prover.

**Not shown here.** Rule (A) end to end on LEZ v0.4.0: the second proof echoing a beacon, finalisation, and releases
against a rule (A) root. This record is the Ethereum side of RFP-022 Sec.2 only: the LEZ program's own refusals
(altered claims and receipts, `lez/BRIDGE-RESULTS.md` §2, recorded on the release candidates) were not rerun on LEZ
v0.4.0 here.
