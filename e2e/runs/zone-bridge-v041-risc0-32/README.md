# zone-bridge-v041-risc0-32: the bridge's whole round trip with LEZ v0.4.1, the provers and the verifier on RISC Zero 3.2.0

**Run:** 22 December 2026 on one PC, the same steps as [`zone-bridge-v041`](../zone-bridge-v041/README.md) on RISC Zero
3.1.0 ([`tools/rt32.sh`](tools/rt32.sh), times in [`steps.txt`](steps.txt)): the network 17:05–17:38 UTC, the proofs
17:40–17:43, the vault 17:43. Nothing was sent to any public network: the network and vault steps ran in a network
namespace that has only the loopback interface.

**Why.** RISC Zero up to 3.1.0 accepts forged receipts; 3.2.0 fixes it ([our note](../../../docs/security/)). The bridge
relies on it twice: LEZ checks every private transaction, and the vault checks every checkpoint and release. This is the
first run with both on 3.2.0.

**What is new against the run on 3.1.0**
- LEZ v0.4.1 `34782113` with [our patch](../zone-v041-standalone-risc0-3.2.0/README.md): two version numbers in
  `Cargo.toml` and the lock file. The four sequencers and LEZ's wallet are built from it ([`bundle.txt`](bundle.txt)).
- crown-driver, which makes the bridge's private transactions, with its lock file on risc0-zkvm 3.2.0; the checkpoint
  tools and `ferrata-e2e` as this tree has them (commit `f84705ba`, `lez/scripts/lez-select.sh v0.4.1` applied).
- RISC Zero's own verifier 3.2.0 behind the vault: its code, read from Ethereum, at its own address `0x1C41Bfb0…d7d3`
  ([ADR 0070](../../../docs/decisions/0070-risc-zero-3-2-verifier.md)).

**What is the same:** every program that is proven, byte for byte, and so every image id: `ferrata_lez` `0x2a01b42b…e4c2`
and `ferrata_bridge` `0xb6cafbf7…6c3c` on LEZ, `checkpoint_b_lez040` `0x839ee9f3…c61b` and `release_31` `0xf279af41…a6fd`
at the vault.

| Step | Where | Result |
|---|---|---|
| Four sequencers on a Logos Blockchain 0.4.0 node, the programs deployed (T0 = block 27), two deposits on the vault | LEZ, anvil | applied |
| Claim (public), block 46; **ClaimPrivately**, block 132, and **Burn (private)**, block 173 = T1, each with a real 3.2.0 proof by LEZ's wallet; Burn (public), block 134 | LEZ | applied, and all four sequencers reach the same block 174; the private ones executed, proven and sent in 427.3 s and 371.3 s on the CPU |
| The four attestors sign tip 173 | LEZ | 4 of 4 |
| v0.4.0's block parser on the inscriptions of blocks 2..=174 | node | all 173 accepted; the checkpoint's span 28..=173: 146 blocks, 308 transactions, 849,348 bytes, burns 2, root `0xca03a4eb…33cc` |
| 2 of 4 attestations; F.7's four refusals (below t, an outsider's key, a repeated attestor, a stale tip) | native and guest | each refused by both with the same error ([`checkpoint/refusals/guest.txt`](checkpoint/refusals/guest.txt)) |
| The checkpoint's proof: 21,481,877 user cycles | the PC's GPU | 78.8 s, then its Groth16 wrap; seal of selector `0x2f34b762` (verifier 3.2.0) |
| The two releases' proofs | the PC's GPU | 2.1 s and 1.8 s, then their wraps; the same selector |
| **submitCandidate** (gas 383,398), W warped, **finalizeAttested** (225,485) | anvil | mined; the vault's final state `0x97fe1b1b…9fff` is the journal's new state |
| The release delay warped; **release 0** (gas 451,301) and **release 1** (389,589) | anvil | each paid 999,000,000,000,000 wei to the recipient |
| Each release's and the candidate's calldata called again | anvil | reverted: `NullifierAlreadyUsed` twice, `ParentNotFinal` |

**A node that replays the chain.** Every node checks the private proofs again when it applies a block. We ran that code
(LEZ's `chain_state::apply`, through our `live-driver verify`) from the first block on over this run's recorded chain and
over the one of the run on 3.1.0, each built once on LEZ as released and once with the patch
([`replay/replay.log`](replay/replay.log), [`tools/replay32.sh`](tools/replay32.sh)):

| Recorded chain, with three private transactions | LEZ as released (3.1.0) | LEZ with the patch (3.2.0) |
|---|---|---|
| `zone-bridge-v041`, proven with 3.1.0 | applies all 107 blocks | stops at block 64, the first private one |
| this run, proven with 3.2.0 | stops at block 88, the first private one | applies all 173 blocks |

Both stops are `Invalid privacy preserving execution circuit proof`. So a live network that moves to 3.2.0 needs a block
height from which 3.2.0 applies, with both verifiers in the node, or a start from a saved state.

**Check it:** `python3 -I scripts/verify.py risc0-3.2-bridge` (offline). It verifies every attestation's signature, the
burn leaves and root, the three seals under RISC Zero 3.2.0 against the image ids and journals, the journal's 18 words
against the run's records, and the vault's records, as `lez041-run-zone-bridge` does for the run on 3.1.0. The replay's
four outcomes are read from its log.

**Limits**
- A local network. As in every such run, two parts are stand-ins: the beacon chain LEZ follows, and Ethereum (a local
  anvil with Sepolia's chain id, the two waiting times skipped).
- No vault on 3.2.0 is deployed on a public network, and no LEZ release is on 3.2.0.
- No forged receipt was made. The refusal of 3.1.0 proofs is shown for LEZ in the replay above and in
  [the run before](../zone-v041-standalone-risc0-3.2.0/README.md), and for a vault in
  [`risc0-3.2.0-1`](../risc0-3.2.0-1/README.md).
- `prove.json` says `"prover": "r0vm, CPU"`: the tool writes that label always. These three proofs were made by r0vm
  3.2.0's GPU build (`tools/rt32.sh`, step `prove`).
- The vault fixture made from this run is not in the tree.
