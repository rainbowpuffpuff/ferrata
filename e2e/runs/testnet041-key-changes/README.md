# testnet041-key-changes: the checkpoint program follows the public LEZ testnet's own key changes

22 December 2026, on one PC. Ferrata's vault on Sepolia (`0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112`) starts from the four
keys that LEZ's channel was created with. The testnet's operators have changed the channel's keys four times since. This
record shows that the program the vault pins, `checkpoint_lez040` (`0x250c31ce…f34f`), follows those changes, so the vault
needs no replacement when they happen. It holds a real proof of a checkpoint that starts from the four keys, carries the
first three changes and ends with the five keys of that day.

**Nothing was sent to a public network for this record.**

## The changes

| Bedrock slot | date (UTC) | transaction | change | keys after it | signed by |
|---:|---|---|---|---:|---|
| 5389358 | 10 December | `e1eac192…` | `f86f219b…` added | 5 | 3 of 4 |
| 5420080 | 11 December | `13bbf762…` | `431e4ff1…` added | 6 | 4 of 5 |
| 5481837 | 12 December | `e36a97ea…` | `f86f219b…` removed | 5 | 4 of 6 |
| 6398272 | 22 December, 15:47 | `a3c816f5…` | `64314349…` added | 6 | 4 of 5 |

They are the transactions as our Logos Blockchain node served them
([data](../../../checkpoint/attestor/tests/data/testnet041-key-changes/)). Dates follow from the slots: one a second, the
channel's creation at slot 4,518,176 on 30 November, 21:32:56. The program takes a change only if it names the
configuration it replaces and at least t(n) = ⌈2n/3⌉ of the keys before it signed it.

## The checkpoint and its proof

- **Blocks:** 15703 to 15713 of the public testnet, as it served them, and their inscriptions on Bedrock. The tip is block
  15706, inscribed by `09f5c8bf…`; the other four keys of that day inscribed 15707, 15708, 15710 and 15713.
- **From four keys to five:** the state it continues holds the vault's four keys, the state it ends in the five after the
  third change. A checkpoint that starts from the five keys themselves ends in the same state.
- **Configuration:** the public vault's own (`lezConfigId` `0x1df9bec0…85c5`).
- **Proof:** 16 segments, 14,860,255 cycles; 63.8 s on the PC's GPU, 32 s to wrap it to a 260-byte Groth16 seal; RISC Zero
  3.2.0 ([steps](steps.txt)).
- **Accepted** by RISC Zero's own verifier 3.2.0 on Sepolia, directly, behind its stop and through its router; refused with
  one byte changed, and by verifier 3.1.0 ([read-only calls](sepolia-verifiers.txt)).

## What it does not show

- It is not a checkpoint our vault could take: the vault's genesis is block 21865, later than these blocks, and its
  verifier is 3.1.0. The state at block 15702 is ours: the real block, the four keys and an empty burn tree.
- A checkpoint under the keys of 22 December cannot be made today. Of the six, only the four founding keys inscribe
  blocks, and rule (A) needs four keys besides the tip's producer. The public return leg therefore stays on the founding
  keys ([ADR 0068](../../../docs/decisions/0068-public-testnet-rule-a-founding-keys-and-derived-wait.md)).
- `ferrata_rule_a build`, which makes the public checkpoints, does not add changes by itself; `ferrata_key_changes` adds
  them to an input it made.

## Check it

```sh
python3 -I scripts/verify.py testnet041-key-changes   # about 2 s: the changes' hashes, order and signatures, both states, the seal
cd checkpoint/attestor && cargo test --locked --features lez-0-4-0 --test key_changes   # the program's own code, and what it refuses
```

The input (`key-changes.input`) was made with `ferrata_rule_a build` over `checkpoint/attestor/tests/data/rule-a-15706` with the
vault's parameters (`e2e/runs/testnet041-bridge-1/params/params-A.json`), then `ferrata_key_changes`; the proof with
[`prove-gpu.sh`](../risc0-3.2.0-1/tools/prove-gpu.sh).
