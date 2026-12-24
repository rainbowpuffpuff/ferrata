# Rule (A)'s two checkpoints made by two Logos modules, on the public testnet's data (RFP-022 U.1; ADR 0080)

On 19 and 20 December 2026 the first return trip on the public testnets needed two checkpoint proofs, and command-line
programs made both ([`testnet041-return-1`](../testnet041-return-1/README.md)). Here `ferrata_attestor_module`'s collector
and `ferrata_relayer_module`'s prover make both again, in one headless Logos Core, from the same public data. The proofs
are new and real, and the public vault's own code takes them.

**Nothing was sent to a public chain.** Ethereum is two private copies of Sepolia (anvil), each taken one block before the
public transaction it repeats. The modules' LEZ and Logos Blockchain are the public ones as they stood that day.

## How it ran

```sh
e2e/runs/logoscore-rulea/run.sh OUT WORK     # its header names the environment it needs
```

| Step | Time | What came of it |
|---|---:|---|
| Logos Core: ferrata_attestor_module and ferrata_relayer_module | 5 s | ["ferrata_relayer_module","ferrata_attestor_module","package_manager","storage_module","package_downloader","modules_state","capability_module"] |
| A: a private copy of Sepolia at block 12370067; the two daemons | 13 s | the vault's final state is its genesis state; the relayer: {"burns":2,"accepted":0} (needs-checkpoint.json) |
| A: the collector builds the checkpoint's input | 15 s | checkpoint-22452.json: 619 blocks, 2 burns, 6784849 bytes, sha256 0xc7212651a4eb4c1b770c631b511c5b8eb27a32223261773a34d497ac8edf63ec: the public run's blocks, burns and signers; tip 22452, the public run's 22448 |
| A: the relayer proves it, wraps it and submits the candidate | 1,019 s | proof 845 s, wrap 172 s, gas 474869; the vault holds the candidate 0xe616fefe50363e5c788dc7a06b1e55baeb4d10238deee7844914495ed3c20883 |
| B: a private copy of Sepolia at block 12373793; the two daemons again | 23 s | the public candidate's wait is over, beacon 1 recorded, its Echo on LEZ (needs-finalization.json) |
| B: the collector builds the second input | 26 s | finalize-22448-1.json: 9640086 bytes, sha256 0x2f7cffdc409b2f3c90c48fb8a0977decbf23843430ce1b104bc4b2ea0227629a: the public run's input, byte for byte |
| B: the relayer proves it, wraps it and finalises | 2,014 s | proof 1427 s, wrap 212 s, gas 471086; the vault's final state is 0x1455d4a5abde1384ea4d402d7a4a261be47753f5811e9b9419eb4fd9dfcdd5d7 |
| B: that day's two releases, paid by the vault under this checkpoint | 6 s | 997000000000000 wei to 0x2e7c6bdd9d5f77dddba0ed1263d6c39687b5d301, 997000000000000 wei to 0xf85f6b96b760c214d09977d0d88dcbd1d8df2e75 |
| nothing was sent to a public chain | 0 s | 607 requests through view.py, all reads |

| | The candidate | The finalisation |
|---|---|---|
| Copy of Sepolia at block | 12,370,067 | 12,373,793 |
| Input | 6,784,849 bytes, SHA-256 `0xc7212651a4eb4c1b…` | 9,640,086 bytes, SHA-256 `0x2f7cffdc409b2f3c…` |
| Tip | LEZ block 22,452 | LEZ block 22,448 |
| Beside the public run's input | the same blocks, burns and signers; the tip is four blocks later | the same, byte for byte |
| Proof (r0vm 3.1.0, a shared RTX 5070 Ti) | 845 s | 1,427 s |
| Groth16 wrap | 172 s | 212 s |
| Vault call | `submitCandidate`, 474,869 gas | `finalize` with beacon 1, 471,086 gas |

The two tips differ for a reason. The collector cuts a candidate at the newest block that enough other keys support. On 19
December the operator named the tip by hand: the block of the last burn, 22,448. The finalisation's tip comes from the
candidate it finalises, and here that is the public one, so its input could be compared byte for byte. LEZ's RPC then
listed the zone's last 403 blocks as pending and lists them as final today; `view.py` serves the status they had. That
status is outside every block's hash.

One attempt at the second proof ended with an error of `r0vm` (exit status 101; its output was not kept; other programs were
using the same GPU). The relayer said so in a `job-deferred` line and started it again by itself. The proof's time above is the
successful attempt's.

After the finalisation the relayer paid that day's two releases under the new checkpoint: 997,000,000,000,000 wei to
`0x2e7c6bdd9d5f77dddba0ed1263d6c39687b5d301` and 997,000,000,000,000 wei to `0xf85f6b96b760c214d09977d0d88dcbd1d8df2e75`. Their proofs are the
public run's own (`testnet041-return-1/proofs/release/`).

## What is real, and what stands in

- **Real:** the zone's blocks and the channel's inscriptions; the collector's checks of each against the other; both proofs
  and both Groth16 seals; the vault's code and RISC Zero's verifier 3.1.0, as deployed on Sepolia.
- **`r0vm`** was started through a script of ours that picks RISC Zero's r0vm 3.1.0 built for this GPU and the size of its
  segments. The relayer checks every receipt itself before it uses it.
- **[`view.py`](../logoscore-rulea/view.py)** stands between the modules and the two public networks. It serves the node's tip, its last irreversible
  block and the channel's configuration as the public run recorded them, the node's blocks up to that tip from a synced
  node of ours, and the zone's blocks up to that day's head from LEZ's public RPC. It only reads. Every request is a line
  of `run/view-A.log` and `run/view-B.log`.
- **The relayer's side of the zone** is `view.py` too (`--lez-devnet`). It lists the bridge's calls that it decodes from the
  zone's blocks. The relayer module reaches a zone through `lez_core`, which cannot follow LEZ's public testnet: the
  zone's sequencer configuration is not published (ADR 0080). On a zone of our own the module used `lez_core`
  ([row 355](../../../docs/EVIDENCE.md)).
- **The beacon and its `Echo`** were already there: recorded and sent on 20 December. That the relayer records a beacon
  and sends the `Echo` itself is shown by its tests (`rule_a_records_the_beacon_sends_its_echo_then_asks_for_the_second_proof`
  in `cli/src/relayerd.rs`), not here.
- **The relayer's Ethereum account** is the public run's address, impersonated on the copies. Its key was not used.

## Files

- `run/steps.tsv`, `run/facts.json`: the steps and the figures above
- `run/calls.jsonl`: the calls made to both modules through `logosctl`, with the replies
- `run/relayer-A.jsonl`, `run/relayer-B.jsonl`: the relayer's own lines; `run/collector-A.json`, `run/collector-B.json`: the
  collector's status after each input; `run/candidate-input.json`, `run/finalize-input.json`: what each input holds
- `run/candidate-calldata.hex`, `run/finalize-calldata.hex` and the two receipts: what the vault was sent, seals included
- `run/view-A.log`, `run/view-B.log`: every request to the two networks
- `run/versions.txt`: the programs and packages, with their SHA-256

`python3 -I scripts/verify.py rulea-by-modules` checks these files: the inputs against the public run's, both seals with
RISC Zero's verifying key, and the figures stated here.
