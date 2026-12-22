# LEZ v0.4.1 on RISC Zero 3.2.0, on a local network: a 3.1.0 proof refused, a 3.2.0 proof accepted

**Run:** 22 December 2026, 16:39–16:48 UTC, on one PC ([`run.log`](run.log), [`facts.json`](facts.json)). Real proofs
(`RISC0_DEV_MODE` unset). One sequencer, LEZ's own mock of Bedrock. Nothing was sent to any public network.

**Why.** On 15 December 2026 RISC Zero published three advisories: versions up to 3.1.0, zkVM and verifiers, can accept
a forged receipt; 3.2.0 fixes them ([our note](../../../docs/security/)). LEZ v0.4.1 checks every private transaction
with RISC Zero 3.1.0. This run shows what the move to 3.2.0 takes and does.

**The change:** two version numbers in `Cargo.toml` and 12 packages in `Cargo.lock`, no line of source
([`lez-v0.4.1-risc0-3.2.0.patch`](lez-v0.4.1-risc0-3.2.0.patch), on LEZ v0.4.1 `34782113`). It moves the host crates
(`risc0-zkvm` 3.1.0 to 3.2.0, `risc0-build` 3.0.7 to 3.0.8 and what they depend on). The programs LEZ ships as binaries
(`artifacts/`) are the same files afterwards, so no program id changes.

| | |
|---|---|
| The patched sequencer | builds and starts: block 2 after 21 s, block 37 after 549 s |
| A public transfer | receipt `success: true` |
| A private transfer by LEZ's own v0.4.1 wallet, unmodified, proven with r0vm 3.1.0 | **refused** by the patched sequencer: `Invalid privacy preserving execution circuit proof`. No transaction hash, no receipt, and the chain went on (block 4 to 7) ([`logs/private-3.1.0.log`](logs/private-3.1.0.log)) |
| Control: the same wallet and the same prover against the unpatched v0.4.1 sequencer, the same PC, 13:06 UTC that day | accepted ([`control-3.1.0-on-v0.4.1.log`](control-3.1.0-on-v0.4.1.log)) |
| The same transfer by the patched wallet, proven with r0vm 3.2.0 | **accepted** in block 36: receipt `success: true`, 443 s on the CPU, with the gas and the fee it costs on 3.1.0 (409,764 execution, 235,661 storage, base fee 5,163,400) |

The unmodified wallet is the binary of [`../zone-v041-standalone-1/`](../zone-v041-standalone-1/README.md) (sha256
`552f8b51…d507`, `sha256_wallet` there). In the refused transfer and its control the prover is r0vm 3.1.0 built with
CUDA, with the Keccak circuit on the CPU (our own build: the card's 16 GB are too few for that circuit). The accepted
one is RISC Zero's released r0vm 3.2.0 (`sha256_r0vm` in `facts.json`). `sha256_sequencer_service` in `facts.json` is the
bundle's other sequencer, unpatched and not used here.

**What a live network has to decide.** A sequencer on 3.2.0 refuses every private transaction proven with 3.1.0, so
wallets and sequencers have to move together. Every node also checks the private proofs again when it applies a block
(`lez/chain_state/src/apply.rs:741`, which reaches the same `receipt.verify` as this refusal). So a node on
3.2.0 that starts from genesis stops at the first old block with a 3.1.0 private transaction: tested with two recorded
chains in [the bridge's round trip on 3.2.0](../zone-bridge-v041-risc0-32/README.md). That leaves a block height from
which 3.2.0 applies, with both verifiers in the node, or a start from a saved state.

**Not shown here:** the bridge (no program was deployed), more than one sequencer, a real Logos Blockchain node, and a
forged receipt (none was made).

**Files:** [`tools/`](tools/) holds the two scripts: `build-lez32.sh` patches and builds LEZ, `zone-lez32.sh` runs
[`checkpoint/attestor/zone-v040.sh`](../../../checkpoint/attestor/zone-v040.sh)'s `standalone` with the refused transfer
added. [`logs/`](logs/) and [`blocks/`](blocks/) are as in the run it follows. Paths of the PC were removed
(`scripts/scrub_records.py`).
